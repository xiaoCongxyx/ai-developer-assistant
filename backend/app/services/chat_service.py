from sqlalchemy.orm import Session

from app.core.config import settings
from app.providers.llm import chat, chat_stream
from app.schemas.chat import ChatMessage
from app.services.history_summary import summarize_omitted_history
from app.services.prompt_builder import PromptBuilder
from app.services.prompt import get_default_prompt
from app.providers.llm import chat_with_tools
from app.services.tools import tool_registry
import logging
import time
import asyncio
import inspect
import json
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ========== 工具调用结果缓存 ==========
# 简单内存缓存：key = 工具名 + 参数，value = (结果, 过期时间)
# 只缓存结果短期不变、且已经注册的工具。
_tool_cache: dict[str, tuple[str, float]] = {}
_CACHE_TTL = 60  # 缓存有效期：60 秒

def _get_cache_key(tool_name: str, args: str) -> str:
    """
    生成缓存 key。
    使用工具名和参数 JSON 字符串作为 key。
    """
    return f"{tool_name}:{args}"

def _get_cached_result(tool_name: str, args: str) -> str | None:
    """获取缓存结果，过期返回 None"""
    key = _get_cache_key(tool_name, args)
    if key in _tool_cache:
        # 获取缓存结果和过期时间
        result, expire_time = _tool_cache[key]
        # 如果未过期，返回结果
        if time.time() < expire_time:
            return result
        else:
            # 过期删除
            del _tool_cache[key]
    return None

def _set_cached_result(tool_name: str, args: str, result: str) -> None:
    """写入缓存"""
    key = _get_cache_key(tool_name, args)
    _tool_cache[key] = (result, time.time() + _CACHE_TTL)


def inject_knowledge_base_id(
    tool_name: str,
    args: dict,
    knowledge_base_id: int | None,
) -> dict:
    """
    把本次请求的知识库范围注入需要按库过滤的工具。

    检索和列文档都属于这个范围。模型不负责填写知识库 ID，
    ID 来自用户这次请求，由业务层写入。
    这样模型不会猜 ID，选中的知识库也不会在执行时丢掉。

    请求没有指定知识库时不注入，工具仍按全部知识库处理。
    """
    scoped_tools = {"search_knowledge_base", "list_documents"}
    if tool_name not in scoped_tools or knowledge_base_id is None:
        return args
    return {**args, "knowledge_base_id": knowledge_base_id}


def parse_tool_arguments(raw: str | None) -> dict:
    """
    把模型给出的工具参数字符串解析成字典。

    arguments 来自模型。空字符串和非法 JSON 都按空参数继续，
    避免一次坏参数把整轮对话打挂。
    """
    if not raw or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    return parsed


def message_needs_code_tool(message: str) -> bool:
    """
    判断当前这句话是否再给一次代码工具机会。

    只看这一句，不看历史。关键词是临时规则，
    「写」会命中很多普通句子，所以这不是意图识别。
    """
    keywords = ["解释", "讲解", "分析", "这段代码", "代码", "写", "生成", "实现", "编写"]
    return any(keyword in message for keyword in keywords)


async def execute_registered_tool(tool_name: str, args: dict) -> tuple[str, list | None]:
    """
    按注册表执行一个工具。

    聊天服务不按工具名再写一套调用。解释代码、生成代码、检索和列文档都走这里。
    工具返回 dict 时，content 进入对话，references 交给调用方。
    工具返回字符串时，没有引用。
    """
    tool = tool_registry.get(tool_name)
    if tool is None:
        return "工具不存在", None

    # 同步函数调用后直接得到返回值。async 函数调用后得到协程，必须 await 才会执行。
    # 这里只检查函数定义，不会把工具提前调用一次。
    if inspect.iscoroutinefunction(tool.func):
        raw_result = await tool.func(**args)
    else:
        raw_result = tool.func(**args)

    if isinstance(raw_result, dict):
        content = raw_result.get("content", str(raw_result))
        return str(content), raw_result.get("references")
    return str(raw_result), None


def merge_references(current: list[dict], incoming: list[dict] | None) -> list[dict]:
    """
    合并多次检索的引用，并按 chunk_id 去重。

    页面只解析一次 [REFERENCES]。补检索发生在回答开始之前，
    所以要把几次检索的片段合成一份，再一次性发给前端。
    同一个片段被两次命中时，保留先出现的那条。
    """
    if not incoming:
        return current

    seen = {item.get("chunk_id") for item in current}
    merged = list(current)
    for item in incoming:
        chunk_id = item.get("chunk_id")
        if chunk_id in seen:
            continue
        seen.add(chunk_id)
        merged.append(item)
    return merged


class ChatService:
    """
    AI Developer Assistant 聊天业务服务。
    当前链路：
        组装提示词 → 判断是否检索 → 执行工具 → 调用 LLM
    检索片段由工具格式化后写回对话，不在第一次组消息时插入。

    """

    def __init__(
        self,
        prompt_builder: PromptBuilder
    ) -> None:
        """
        Args:
            prompt_builder: 提示词构建服务。
        检索服务不放在这里。工具通过 set_retrieval_service 拿到它。
        """
        self.prompt_builder = prompt_builder

    async def _judge_need_search(self, messages: list) -> bool:
        """
        判断用户问题是否需要检索知识库。
        单独调用一次模型，只做判断，不给工具。
        这样可以把「决策」和「执行」分开，更可控。
        """
        # 构建判断消息
        judge_messages = messages + [
            {
                "role": "user",
                "content": (
                    "你是一个知识库检索判断助手。\n"
                    "请判断用户的问题是否需要查询知识库来回答。\n"
                    "判断规则：\n"
                    "- 如果问题涉及技术知识、编程概念、项目文档、具体知识点，需要检索 → true\n"
                    "- 如果是日常闲聊、问候、时间查询、简单计算，不需要检索 → false\n"
                    "只返回 JSON，格式必须是：{\"need_search\": true} 或 {\"need_search\": false}\n"
                    "不要输出其他任何内容。"
                )
            }
        ]

        # 调用模型做判断（不传 tools）
        judge_result = await chat(judge_messages)

        # 解析判断结果，默认不检索（更安全）
        need_search = False
        try:
            # 尝试提取 JSON 
            import re
            # 使用正则表达式提取 JSON 字符串
            json_match = re.search(r'\{.*\}', judge_result)
            if json_match:
                # 解析 JSON 字符串
                parsed = json.loads(json_match.group())
                # 获取 need_search 字段，默认不检索
                need_search = parsed.get("need_search", False)
        except Exception:
            # 解析失败时，默认不检索
            logger.warning("解析检索判断结果失败，默认不检索")

        logger.info(f"检索判断结果 | need_search={need_search}")
        return need_search

    async def _judge_search_enough(self, messages: list) -> bool:
        """
        判断当前检索结果是否足够回答问题。
        """
        judge_enough_messages = messages + [
            {
                "role": "user",
                "content": (
                    "你是一个检索质量判断助手。\n"
                    "请根据上面已经检索到的内容，判断是否足够回答用户的问题。\n"
                    "判断规则：\n"
                    "- 如果检索结果已经包含回答问题所需的关键信息 → {\"enough\": true}\n"
                    "- 如果检索结果太少、不相关、或缺少关键信息 → {\"enough\": false}\n"
                    "只返回 JSON，格式必须是：{\"enough\": true} 或 {\"enough\": false}\n"
                    "不要输出其他任何内容。"
                )
            }
        ]

        enough_result = await chat(judge_enough_messages)
        enough = True
        try:
            import re
            json_match = re.search(r'\{.*\}', enough_result)
            if json_match:
                parsed = json.loads(json_match.group())
                enough = parsed.get("enough", True)
        except Exception:
            logger.warning("解析检索质量判断失败，默认认为结果足够")

        logger.info(f"检索质量判断 | enough={enough}")
        return enough

    async def _history_summary_if_needed(
        self,
        history: list[ChatMessage],
        db: Session | None = None,
        conversation_id: int | None = None,
    ) -> str | None:
        """
        超长历史时摘要被截断部分；失败/无需截断返回 None（走静态说明）。

        有 conversation_id 且库里已有 summary，且自上次摘要后 history
        增量 < CHAT_HISTORY_SUMMARY_REFRESH_EVERY → 复用；否则重算并写回。
        """
        max_n = settings.CHAT_HISTORY_MAX_MESSAGES
        if max_n <= 0 or len(history) <= max_n:
            return None

        from app.models.conversation import Conversation

        conv = None
        if db is not None and conversation_id is not None:
            conv = db.get(Conversation, conversation_id)
            refresh_every = settings.CHAT_HISTORY_SUMMARY_REFRESH_EVERY
            if (
                conv is not None
                and (conv.summary or "").strip()
                and conv.summary_message_count is not None
                and (len(history) - conv.summary_message_count) < refresh_every
            ):
                return conv.summary.strip()

        omitted = history[:-max_n]
        summary = await summarize_omitted_history(omitted)
        if not summary:
            return None

        if conv is not None:
            conv.summary = summary
            conv.summary_message_count = len(history)
            db.commit()

        return summary

    async def chat(
        self,
        db: Session,
        message: str,
        history: list[ChatMessage],
        knowledge_base_id: int | None = None,
        conversation_id: int | None = None,
    ) -> tuple[str, list]:
        """
        完整返回模式。
        组装提示词 → 判断是否检索 → 执行工具 → 一次返回完整回答。
        检索片段由工具写回对话，不在第一次组消息时插入。
        """

        # 获取默认提示词
        default_prompt = get_default_prompt(db)
        if default_prompt is None:
            raise ValueError("默认 Prompt 不存在")

        # 第一次只放规则、历史和当前问题。检索结果稍后作为工具消息进入。
        history_summary = await self._history_summary_if_needed(
            history, db=db, conversation_id=conversation_id,
        )
        messages = self.prompt_builder.build_messages(
            system_prompt=default_prompt.content,
            history=history,
            query=message,
            history_summary=history_summary,
        )

        # ========== 第一步：判断是否需要检索知识库 ==========
        # 调用独立方法做判断，避免和 chat_stream 重复代码
        need_search = await self._judge_need_search(messages)

        # ========== 第二步：根据判断结果决定是否进入工具调用 ==========
        tools = tool_registry.list_tools()
        search_tools = [t for t in tools if t["function"]["name"] == "search_knowledge_base"]

        if need_search:
            result = await chat_with_tools(
                messages,
                tools=search_tools if search_tools else None,
                force_tool="search_knowledge_base",
            )
            max_search_steps = settings.AGENT_MAX_SEARCH_STEPS
        else:
            result = {"tool_calls": None, "content": None}
            max_search_steps = 0

        search_count = 0
        retrieval_chunks = []
        # 工具轮次预算来自配置，流式/非流式共用同一套
        max_steps = settings.AGENT_MAX_TOOL_STEPS
        step = 0

        while result.get("tool_calls") and step < max_steps:
            step += 1

            if need_search:
                is_search = any(
                    tc.function.name == "search_knowledge_base"
                    for tc in result["tool_calls"]
                )
                if is_search:
                    if search_count >= max_search_steps:
                        logger.info("已达到最大检索次数，停止继续检索")
                        break
                    search_count += 1

            # 同一轮的每个工具都要执行。
            # 先全部执行完，再写一条 assistant，避免每个工具各占一条 assistant。
            # 这里按顺序 await，不把流式的并行、超时和重试搬过来。
            finished = []
            for tool_call in result["tool_calls"]:
                tool_name = tool_call.function.name
                try:
                    # 知识库 ID 仍在调用前注入；这里只负责执行和拆分返回值。
                    args = inject_knowledge_base_id(
                        tool_name,
                        parse_tool_arguments(tool_call.function.arguments),
                        knowledge_base_id,
                    )
                    tool_output, references = await execute_registered_tool(tool_name, args)
                    if references:
                        retrieval_chunks = merge_references(retrieval_chunks, references)
                except Exception as e:
                    logger.error(f"工具 {tool_name} 执行失败: {e}")
                    tool_output = f"工具执行失败: {str(e)}"
                finished.append((tool_call, tool_output))

            if finished:
                messages.append({
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [item[0] for item in finished],
                })
            for tool_call, tool_output in finished:
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": tool_output,
                })

            result = await chat_with_tools(messages, tools=tools if tools else None)

        # ========== 第三步：判断检索结果是否足够 ==========
        # 调用独立方法判断，避免重复代码
        if need_search and search_count > 0 and search_count < max_search_steps:
            enough = await self._judge_search_enough(messages)
            if not enough:
                # 资料不够时再检索一次，但仍执行已注册的检索工具。
                # 模型只补充 query，知识库 ID 由本次请求注入。
                # 工具返回的 content 直接进入对话，不再中间总结一次。
                result = await chat_with_tools(
                    messages,
                    tools=search_tools if search_tools else None,
                    force_tool="search_knowledge_base",
                )
                if result.get("tool_calls"):
                    # 和非流式主循环、流式补检索使用同一条消息协议。
                    # 这一轮执行了几个检索，就放进同一条 assistant。
                    finished = []
                    for tool_call in result["tool_calls"]:
                        if tool_call.function.name != "search_knowledge_base":
                            continue
                        args = inject_knowledge_base_id(
                            tool_call.function.name,
                            parse_tool_arguments(tool_call.function.arguments),
                            knowledge_base_id,
                        )
                        tool_output, references = await execute_registered_tool(
                            tool_call.function.name,
                            args,
                        )
                        if references:
                            retrieval_chunks = merge_references(retrieval_chunks, references)
                        finished.append((tool_call, tool_output))
                        search_count += 1

                    if finished:
                        messages.append({
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [item[0] for item in finished],
                        })
                    for tool_call, tool_output in finished:
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": tool_output,
                        })


        # ========== 给模型一次调用工具的机会 ==========
        # 和流式使用同一条规则。普通问答不再多打一轮工具请求。
        if not result.get("tool_calls") and message_needs_code_tool(message):
            result = await chat_with_tools(
                messages,
                tools=tools if tools else None,
            )

            # 如果模型决定调用工具，这一轮里的每个都要执行。
            # 再给一次机会只决定要不要多打一轮，不改变消息形状。
            if result.get("tool_calls"):
                finished = []
                for tool_call in result["tool_calls"]:
                    tool_name = tool_call.function.name
                    args = inject_knowledge_base_id(
                        tool_name,
                        parse_tool_arguments(tool_call.function.arguments),
                        knowledge_base_id,
                    )
                    tool_output, references = await execute_registered_tool(tool_name, args)
                    if references:
                        retrieval_chunks = merge_references(retrieval_chunks, references)
                    finished.append((tool_call, tool_output))

                if finished:
                    messages.append({
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [item[0] for item in finished],
                    })
                for tool_call, tool_output in finished:
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": tool_output,
                    })

        # 最终生成回答
        final_result = await chat(messages)
        return final_result, retrieval_chunks

    async def chat_stream(
        self, 
        db: Session, 
        message: str, 
        history: list[ChatMessage], 
        knowledge_base_id: int | None = None,
        conversation_id: int | None = None,
    ):
        """
        流式返回模式。

        组装提示词 → 判断是否检索 → 执行工具 → 流式输出回答。
        检索片段由工具写回对话，不在第一次组消息时插入。
        """

        # 获取默认提示词    
        default_prompt = get_default_prompt(db)
        if default_prompt is None:
            raise ValueError("默认 Prompt 不存在")

        # 第一次只放规则、历史和当前问题。检索结果稍后作为工具消息进入。
        history_summary = await self._history_summary_if_needed(
            history, db=db, conversation_id=conversation_id,
        )
        messages = self.prompt_builder.build_messages(
            system_prompt=default_prompt.content,
            history=history,
            query=message,
            history_summary=history_summary,
        )

        # ========== 第一步：判断是否需要检索知识库 ==========
        # 调用独立方法做判断，避免和 chat 方法重复代码
        need_search = await self._judge_need_search(messages)

        # ========== 第二步：根据判断结果决定是否进入工具调用 ==========
        tools = tool_registry.list_tools()
        # 需要检索时，只允许调用检索工具，限制工具范围
        search_tools = [t for t in tools if t["function"]["name"] == "search_knowledge_base"] 

        if need_search:
            # 需要检索，强制先检索一次
            result = await chat_with_tools(
                messages,
                tools=search_tools if search_tools else None,
                force_tool="search_knowledge_base",
            )
            # 检索次数预算来自配置（含强制首检）
            max_search_steps = settings.AGENT_MAX_SEARCH_STEPS
        else:
            # 不需要检索，直接让模型回答（不给工具）
            result = {"tool_calls": None, "content": None}
            max_search_steps = 0

        # 记录已执行的检索次数
        search_count = 0
        # 多次检索的引用先攒在这里，回答开始前只发送一次。
        stream_references: list[dict] = []

        # 工具轮次预算来自配置，防止模型陷入无限循环
        max_steps = settings.AGENT_MAX_TOOL_STEPS
        step = 0

        # 只要模型还要求调用工具，并且检索次数没超过限制，就继续循环
        while result.get("tool_calls") and step < max_steps:
            # 步数控制
            step += 1

            # 检索次数控制
            if need_search:
                # 判断是否需要检索
                is_search = any(
                    tc.function.name == "search_knowledge_base" 
                    for tc in result["tool_calls"]
                )
                # 如果需要检索，则继续检索
                if is_search:
                    if search_count >= max_search_steps:
                        logger.info("已达到最大检索次数，停止继续检索")
                        break
                    search_count += 1

            # ========== 并行执行工具调用 ==========
            # 当模型一次返回多个 tool_calls 时，并行执行它们，减少总等待时间
            async def run_single_tool(tool_call):
                """
                执行单个工具调用。
                
                返回：(tool_call, tool_output, chunks, success)
                - tool_call: 原始工具调用对象
                - tool_output: 工具执行结果（字符串）
                - chunks: 如果是检索工具，返回检索到的片段；否则为 None
                - success: 是否执行成功
                """
                # 记录工具名称
                tool_name = tool_call.function.name
                # 记录工具调用开始时间
                start_time = time.perf_counter()
                # 记录工具调用是否成功
                success = False
                # 记录工具输出
                tool_output = ""
                # 记录检索结果
                chunks = None

                # ========== 检查缓存 ==========
                # 只对结果短期不变的工具使用缓存
                cacheable_tools = {"get_current_time"}
                arguments = tool_call.function.arguments or "{}"
                # 如果工具在缓存able_tools中，则检查缓存
                if tool_name in cacheable_tools:
                    # 获取缓存结果
                    cached = _get_cached_result(tool_name, arguments)
                    # 如果缓存结果不为空，则返回缓存结果
                    if cached is not None:
                        # 记录日志
                        logger.info(f"工具调用命中缓存 | {tool_name}")
                        # 返回工具调用、缓存结果、检索结果、成功标志
                        return tool_call, cached, None, True

                # ========== 工具执行（带重试） ==========
                # 最多再试 TOOL_CALL_MAX_RETRIES 次（总共 1 + retries 次）
                # 只对超时和临时异常进行重试，避免对确定性错误（如参数错误）做无意义重试
                max_retries = settings.TOOL_CALL_MAX_RETRIES
                retry_count = 0

                while retry_count <= max_retries:
                    try:
                        # 定义执行工具的异步函数
                        async def execute_tool():
                            # nonlocal 让内层函数可以修改外层的 chunks 变量
                            nonlocal chunks

                            # 流式主循环和「再给一次机会」使用同一个执行函数。
                            # 坏参数按空字典继续，规则在 parse_tool_arguments 里。
                            args = parse_tool_arguments(tool_call.function.arguments)
                            args = inject_knowledge_base_id(
                                tool_name,
                                args,
                                knowledge_base_id,
                            )
                            content, refs = await execute_registered_tool(tool_name, args)
                            return content, refs

                        # 15 秒超时控制
                        tool_output, chunks = await asyncio.wait_for(
                            execute_tool(),
                            timeout=settings.TOOL_CALL_TIMEOUT_SECONDS,
                        )
                        success = True

                        # 写入缓存（只对可缓存工具）
                        if tool_name in cacheable_tools:
                            _set_cached_result(tool_name, arguments, tool_output)
                        
                        # 执行成功，跳出重试循环
                        break

                    # ========== 超时处理 ==========
                    except asyncio.TimeoutError:
                        retry_count += 1
                        # 如果已经达到最大重试次数，则最终失败
                        if retry_count > max_retries:
                            tool_output = (
                                f"工具调用超时（超过 {settings.TOOL_CALL_TIMEOUT_SECONDS:g} 秒），"
                                "请稍后重试或换一种方式提问。"
                            )
                            logger.warning(
                                "工具调用超时 | %s | 超过 %g 秒",
                                tool_name,
                                settings.TOOL_CALL_TIMEOUT_SECONDS,
                            )
                            success = False
                        else:
                            # 还可以重试，记录日志后继续循环
                            logger.warning(f"工具调用超时，准备重试 | {tool_name} | 第 {retry_count} 次")
                            continue

                    # ========== 异常处理 ==========
                    except Exception as e:
                        retry_count += 1
                        # 如果已经达到最大重试次数，则最终失败
                        if retry_count > max_retries:
                            logger.error(f"工具 {tool_name} 执行失败: {e}", exc_info=True)
                            tool_output = f"工具 {tool_name} 暂时无法使用，请换一种方式提问。"
                            success = False
                        else:
                            # 还可以重试，记录日志后继续循环
                            logger.warning(f"工具调用失败，准备重试 | {tool_name} | 第 {retry_count} 次 | error={e}")
                            continue

                # ========== 记录结构化日志 ==========
                elapsed = time.perf_counter() - start_time
                status = "成功" if success else "失败"
                preview = str(tool_output)[:100].replace("\n", " ")

                logger.info(
                    "tool_call | name=%s | status=%s | elapsed=%.3fs | args=%s | preview=%s",
                    tool_name,
                    status,
                    elapsed,
                    tool_call.function.arguments or "{}",
                    preview,
                )

                return tool_call, tool_output, chunks, success

            # ========== 并行执行所有工具 ==========
            # asyncio.gather 会同时启动多个协程，等全部完成后返回结果
            # return_exceptions=True 保证单个工具失败不影响其他工具
            results = await asyncio.gather(
                *[run_single_tool(tc) for tc in result["tool_calls"]], # 并行执行所有工具
                return_exceptions=True
            )

            # 一轮工具调用只对应一条 assistant。
            # tool_calls 要一次放齐，后面的 tool 消息按相同顺序、用同一个 id 对齐。
            # 协程真的抛出来时不写入这一轮；超时和普通失败已在 run_single_tool 里变成文字结果。
            finished = []
            for item in results:
                if isinstance(item, Exception):
                    logger.error(f"工具执行异常: {item}")
                    continue
                finished.append(item)

            if finished:
                messages.append({
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [item[0] for item in finished],
                })

            for tool_call, tool_output, chunks, success in finished:
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": tool_output,
                })

                # 循环里每一次检索都先累积。
                # 这里还不能发给前端，因为后面可能还有补检索。
                if chunks:
                    stream_references = merge_references(stream_references, chunks)

            # 再次调用模型，看是否还需要工具
            result = await chat_with_tools(messages, tools=tools if tools else None)

        # ========== 第三步：判断检索结果是否足够 ==========
        # 调用独立方法判断，避免重复代码
        if need_search and search_count > 0 and search_count < max_search_steps:
            enough = await self._judge_search_enough(messages)
            if not enough:
                # 结果不够，再强制检索一次
                result = await chat_with_tools(
                    messages,
                    tools=search_tools if search_tools else None,
                    force_tool="search_knowledge_base",
                )
                # 执行这次额外的检索。
                # 补检索和主循环使用同一条消息协议：这一轮执行了几个检索，就放进同一条 assistant。
                if result.get("tool_calls"):
                    finished = []
                    for tool_call in result["tool_calls"]:
                        if tool_call.function.name != "search_knowledge_base":
                            continue

                        # 引用先合并，等回答开始前再发给前端。
                        args = inject_knowledge_base_id(
                            tool_call.function.name,
                            parse_tool_arguments(tool_call.function.arguments),
                            knowledge_base_id,
                        )
                        tool_output, references = await execute_registered_tool(
                            tool_call.function.name,
                            args,
                        )
                        if references:
                            stream_references = merge_references(
                                stream_references,
                                references,
                            )
                        finished.append((tool_call, tool_output))
                        search_count += 1
                        logger.info(f"执行了第二次检索 | search_count={search_count}")

                    if finished:
                        messages.append({
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [item[0] for item in finished],
                        })
                    for tool_call, tool_output in finished:
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": tool_output,
                        })
    
        # ========== 给模型一次调用工具的机会 ==========
        # 如果模型第一次就直接回答了，再给它一次机会看工具。
        # 规则和非流式相同，避免两个接口对同一句话行为不同。
        if not result.get("tool_calls") and message_needs_code_tool(message):
            result = await chat_with_tools(
                messages,
                tools=tools if tools else None,
            )

            # 再给一次机会只决定要不要多打一轮。
            # 模型返回的每个工具都要执行，并写进同一条 assistant。
            if result.get("tool_calls"):
                finished = []
                for tool_call in result["tool_calls"]:
                    tool_name = tool_call.function.name
                    args = inject_knowledge_base_id(
                        tool_name,
                        parse_tool_arguments(tool_call.function.arguments),
                        knowledge_base_id,
                    )
                    tool_output, references = await execute_registered_tool(tool_name, args)
                    if references:
                        stream_references = merge_references(stream_references, references)
                    finished.append((tool_call, tool_output))

                if finished:
                    messages.append({
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [item[0] for item in finished],
                    })
                for tool_call, tool_output in finished:
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": tool_output,
                    })

        # 引用协议只有一段：[REFERENCES] JSON，换行，[ANSWER]，再换行。
        # 前端遇到 [ANSWER] 后会把后续内容当正文，所以不能在回答中途再发一次。
        if stream_references:
            yield f"[REFERENCES]{json.dumps(stream_references, ensure_ascii=False)}\n[ANSWER]\n"

        # 循环结束后，模型不再调用工具，开始流式输出最终回答
        async for chunk in chat_stream(messages):
            yield chunk