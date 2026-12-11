from sqlalchemy.orm import Session

from app.providers.llm import chat, chat_stream
from app.prompts.default import DEFAULT_SYSTEM_PROMPT
from app.schemas.chat import ChatMessage
from app.services.context_builder import ContextBuilder
from app.services.prompt_builder import PromptBuilder
from app.services.retrieval import RetrievalService
from app.services.prompt import get_default_prompt
from app.providers.llm import chat_with_tools
from app.services.tools import tool_registry
from app.services.tools import explain_code, generate_code
from app.schemas.rag import RAGContext
import logging
import time
import asyncio
import json
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ========== 工具调用结果缓存 ==========
# 简单内存缓存：key = 工具名 + 参数，value = (结果, 过期时间)
# 适合结果短期不变的工具，比如 get_current_time、get_weather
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

    完整流水线：
        检索 → 过滤格式化 → 组装提示词 → 调用LLM
    职责：只编排流程、不介入细节；依赖全部外部注入。

    当前负责：
    Retrieval
        ↓
    Context Builder
        ↓
    Prompt Builder
        ↓
    LLM
    """

    def __init__(
        self,
        retrieval_service: RetrievalService,
        context_builder: ContextBuilder,
        prompt_builder: PromptBuilder
    ) -> None:
        """
        ChatService 的初始化方法。
        Args:
            retrieval_service: 检索服务。
            context_builder: 上下文构建服务。
            prompt_builder: 提示词构建服务。
        """
        self.retrieval_service = retrieval_service
        self.context_builder = context_builder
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



    async def chat(
        self,
        db: Session,
        message: str,
        history: list[ChatMessage],
        knowledge_base_id: int | None = None,
        force_search: bool = True,
    ) -> tuple[str, list]:
        """
        完整返回模式：检索→整理→拼词→生成→一次性返回
        工具驱动的聊天：模型决定是否检索知识库、是否调用工具
        """

        # 获取默认提示词
        default_prompt = get_default_prompt(db)
        if default_prompt is None:
            raise ValueError("默认 Prompt 不存在")

        # 初始化空RAG上下文
        empty_context = RAGContext(
            query=message,
            contexts=[],
            context_text="",
        )

        # 第一次构建消息时，不带RAG上下文
        messages = self.prompt_builder.build_rag_messages(
            system_prompt=default_prompt.content,
            history=history,
            rag_context=empty_context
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
            max_search_steps = 2
        else:
            result = {"tool_calls": None, "content": None}
            max_search_steps = 0

        search_count = 0
        retrieval_chunks = []
        max_steps = 3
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

            # 简化版：只处理第一个工具调用（非流式暂不做并行）
            tool_call = result["tool_calls"][0]
            tool_name = tool_call.function.name
            tool_output = ""
            chunks = None

            try:
                # ========== 统一通过工具注册表调用 ==========
                # 现在 search_knowledge_base 已经是真实工具，
                # 不再需要在这里特殊处理检索逻辑。
                tool = tool_registry.get(tool_name)
                if tool is None:
                    tool_output = "工具不存在"
                else:
                    args = inject_knowledge_base_id(
                        tool_name,
                        json.loads(tool_call.function.arguments or "{}"),
                        knowledge_base_id,
                    )

                    # 判断是同步还是异步函数
                    if asyncio.iscoroutinefunction(tool.func):
                        raw_result = await tool.func(**args)
                    else:
                        raw_result = tool.func(**args)

                    # ========== 处理工具返回值 ==========
                    # 如果工具返回 dict（带 content + references），则拆分
                    if isinstance(raw_result, dict):
                        tool_output = raw_result.get("content", str(raw_result))
                        # 这里可以顺便收集 references
                        # 与流式接口相同：每一次检索都合并，不只保留第一步。
                        # 同一个 chunk_id 保留先出现的那条。
                        if raw_result.get("references"):
                            retrieval_chunks = merge_references(
                                retrieval_chunks,
                                raw_result.get("references"),
                            )
                    else:
                        tool_output = str(raw_result)

            except Exception as e:
                logger.error(f"工具 {tool_name} 执行失败: {e}")
                tool_output = f"工具执行失败: {str(e)}"

            messages.append({
                "role": "assistant",
                "content": None,
                "tool_calls": [tool_call],
            })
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
                    tool_call = result["tool_calls"][0]
                    tool_name = tool_call.function.name
                    args = inject_knowledge_base_id(
                        tool_name,
                        json.loads(tool_call.function.arguments or "{}"),
                        knowledge_base_id,
                    )
                    tool = tool_registry.get(tool_name)
                    tool_output = "工具不存在"
                    if tool is not None:
                        if asyncio.iscoroutinefunction(tool.func):
                            raw_result = await tool.func(**args)
                        else:
                            raw_result = tool.func(**args)
                        if isinstance(raw_result, dict):
                            tool_output = raw_result.get("content", str(raw_result))
                            # 补检索的片段并入已有引用。
                            # 直接赋值会让第二次结果盖掉第一次，两个接口的证据就不一样了。
                            retrieval_chunks = merge_references(
                                retrieval_chunks,
                                raw_result.get("references"),
                            )
                        else:
                            tool_output = str(raw_result)

                    messages.append({
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [tool_call],
                    })
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": tool_output,
                    })
                    search_count += 1


        # ========== 给模型一次调用工具的机会 ==========
        if not result.get("tool_calls"):
            result = await chat_with_tools(
                messages,
                tools=tools if tools else None,
            )

            # 如果模型决定调用工具，执行它
            if result.get("tool_calls"):
                tool_call = result["tool_calls"][0]
                tool_name = tool_call.function.name
                args = inject_knowledge_base_id(
                    tool_name,
                    json.loads(tool_call.function.arguments or "{}"),
                    knowledge_base_id,
                )

                if tool_name == "explain_code":
                    tool_output = await explain_code(
                        code=args.get("code", ""),
                        language=args.get("language", "python")
                    )
                elif tool_name == "generate_code":
                    tool_output = await generate_code(
                        requirement=args.get("requirement", ""),
                        language=args.get("language", "python")
                    )
                else:
                    tool = tool_registry.get(tool_name)
                    if tool and asyncio.iscoroutinefunction(tool.func):
                        tool_output = await tool.func(**args)
                    elif tool:
                        tool_output = tool.func(**args)
                    else:
                        tool_output = "工具不存在"

                messages.append({
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [tool_call],
                })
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
        force_search: bool = True,
    ):
        """
        流式返回模式：检索→整理→拼词→生成→流式输出
        工具驱动的聊天：模型决定是否检索知识库、是否调用工具
        """

        # 获取默认提示词    
        default_prompt = get_default_prompt(db)
        if default_prompt is None:
            raise ValueError("默认 Prompt 不存在")

        # 初始化空RAG上下文
        empty_context = RAGContext(query=message, contexts=[], context_text="")
        # 构建消息
        messages = self.prompt_builder.build_rag_messages(
            system_prompt=default_prompt.content,
            history=history,
            rag_context=empty_context,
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
            # 允许最多再检索 2 次
            max_search_steps = 2
        else:
            # 不需要检索，直接让模型回答（不给工具）
            result = {"tool_calls": None, "content": None}
            max_search_steps = 0

        # 记录已执行的检索次数
        search_count = 0
        # 多次检索的引用先攒在这里，回答开始前只发送一次。
        stream_references: list[dict] = []

        # 最多执行 3 步工具调用，防止模型陷入无限循环
        max_steps = 3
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
                cacheable_tools = {"get_current_time", "get_weather"}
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
                # 最多重试 1 次（总共最多执行 2 次）
                # 只对超时和临时异常进行重试，避免对确定性错误（如参数错误）做无意义重试
                max_retries = 1
                retry_count = 0

                while retry_count <= max_retries:
                    try:
                        # 定义执行工具的异步函数
                        async def execute_tool():
                            # nonlocal 让内层函数可以修改外层的 chunks 变量
                            nonlocal chunks
                            
                            # ========== 知识库检索工具 ==========
                            if tool_name == "search_knowledge_base":
                                # 统一调用工具注册表中的真实函数
                                tool = tool_registry.get("search_knowledge_base")
                                if not tool:
                                    return "工具不存在", None
                                
                                args = inject_knowledge_base_id(
                                    tool_name,
                                    json.loads(tool_call.function.arguments or "{}"),
                                    knowledge_base_id,
                                )
                                
                                # 调用工具
                                if asyncio.iscoroutinefunction(tool.func):
                                    raw_result = await tool.func(**args)
                                else:
                                    raw_result = tool.func(**args)

                                # 处理返回值：支持返回 dict（content + references）
                                if isinstance(raw_result, dict):
                                    content = raw_result.get("content", str(raw_result))
                                    refs = raw_result.get("references")
                                    return content, refs
                                else:
                                    return str(raw_result), None
                            
                            # ========== 代码解释工具 ==========
                            elif tool_name == "explain_code":
                                # 解析参数
                                args = json.loads(tool_call.function.arguments or "{}")
                                code = args.get("code", "")
                                # 解析语言
                                language = args.get("language", "python")
                                # 执行代码解释，返回结果
                                result = await explain_code(code=code, language=language)
                                return result, None
                            
                            # ========== 代码生成工具 ==========
                            elif tool_name == "generate_code":
                                args = json.loads(tool_call.function.arguments or "{}")
                                requirement = args.get("requirement", "")
                                language = args.get("language", "python")
                                tool = tool_registry.get("generate_code")
                                if not tool:
                                    return "工具不存在", None
                                result = await tool.func(requirement=requirement, language=language)
                                return result, None
                            
                            # ========== 其他工具 ==========
                            else:
                                tool = tool_registry.get(tool_name)
                                if not tool:
                                    return "工具不存在", None
                                
                                # 解析参数，容错处理
                                raw_args = tool_call.function.arguments or "{}"
                                try:
                                    args = json.loads(raw_args)
                                except json.JSONDecodeError:
                                    args = {}
                                args = inject_knowledge_base_id(
                                    tool_name,
                                    args,
                                    knowledge_base_id,
                                )
                                
                                # 判断是同步还是异步函数
                                if asyncio.iscoroutinefunction(tool.func):
                                    raw_result = await tool.func(**args)
                                else:
                                    raw_result = tool.func(**args)

                                # 处理返回值：支持返回 dict（content + references）
                                if isinstance(raw_result, dict):
                                    content = raw_result.get("content", str(raw_result))
                                    refs = raw_result.get("references")
                                    return content, refs
                                else:
                                    return str(raw_result), None

                        # 15 秒超时控制
                        tool_output, chunks = await asyncio.wait_for(execute_tool(), timeout=15.0)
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
                            tool_output = "工具调用超时（超过 15 秒），请稍后重试或换一种方式提问。"
                            logger.warning(f"工具调用超时 | {tool_name} | 超过 15 秒")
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

            # ========== 把结果写回消息历史 ==========
            for item in results:
                # 如果某个工具抛异常，跳过它
                if isinstance(item, Exception):
                    logger.error(f"工具执行异常: {item}")
                    continue
                
                tool_call, tool_output, chunks, success = item
                
                # 把工具调用请求和结果加入消息历史
                messages.append({
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [tool_call],
                })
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
                # 执行这次额外的检索
                if result.get("tool_calls"):
                    for tool_call in result["tool_calls"]:
                        if tool_call.function.name != "search_knowledge_base":
                            continue

                        # 与非流式补检索相同：只执行检索工具。
                        # 引用先合并，等回答开始前再发给前端。
                        args = inject_knowledge_base_id(
                            tool_call.function.name,
                            json.loads(tool_call.function.arguments or "{}"),
                            knowledge_base_id,
                        )
                        tool = tool_registry.get(tool_call.function.name)
                        tool_output = "工具不存在"
                        if tool is not None:
                            if asyncio.iscoroutinefunction(tool.func):
                                raw_result = await tool.func(**args)
                            else:
                                raw_result = tool.func(**args)
                            if isinstance(raw_result, dict):
                                tool_output = raw_result.get("content", str(raw_result))
                                stream_references = merge_references(
                                    stream_references,
                                    raw_result.get("references"),
                                )
                            else:
                                tool_output = str(raw_result)

                        messages.append({
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [tool_call],
                        })
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": tool_output,
                        })
                        search_count += 1
                        logger.info(f"执行了第二次检索 | search_count={search_count}")
    
        # ========== 给模型一次调用工具的机会 ==========
        # 如果模型第一次就直接回答了，再给它一次机会看工具
        # 这样可以减少模型「该调用工具却没调用」的情况
        # 只有当用户消息里明显包含代码相关意图时，才给这次机会
        # 避免问时间、闲聊等场景被错误调用工具
        code_related_keywords = ["解释", "讲解", "分析", "这段代码", "代码", "写", "生成", "实现", "编写"]
        is_code_related = any(keyword in message for keyword in code_related_keywords)

        if not result.get("tool_calls") and is_code_related:
            result = await chat_with_tools(
                messages,
                tools=tools if tools else None,
            )

            if result.get("tool_calls"):
                tool_call = result["tool_calls"][0]
                tool_name = tool_call.function.name
                args = inject_knowledge_base_id(
                    tool_name,
                    json.loads(tool_call.function.arguments or "{}"),
                    knowledge_base_id,
                )

                if tool_name == "explain_code":
                    tool_output = await explain_code(
                        code=args.get("code", ""),
                        language=args.get("language", "python")
                    )
                elif tool_name == "generate_code":
                    tool_output = await generate_code(
                        requirement=args.get("requirement", ""),
                        language=args.get("language", "python")
                    )
                else:
                    tool = tool_registry.get(tool_name)
                    if tool and asyncio.iscoroutinefunction(tool.func):
                        tool_output = await tool.func(**args)
                    elif tool:
                        tool_output = tool.func(**args)
                    else:
                        tool_output = "工具不存在"

                messages.append({
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [tool_call],
                })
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