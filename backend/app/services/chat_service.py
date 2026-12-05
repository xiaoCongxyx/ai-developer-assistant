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
from app.schemas.rag import RAGContext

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
        self.retrieval_service = retrieval_service
        self.context_builder = context_builder
        self.prompt_builder = prompt_builder

    async def chat(
        self,
        db: Session,
        message: str,
        history: list[ChatMessage],
        knowledge_base_id: int | None = None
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
            rag_context=empty_context  # 先不带RAG上下文
        )

        # 第一次调用模型，获取工具调用
        tools = tool_registry.list_tools()
        # result = await chat_with_tools(messages, tools=tools if tools else None)
        result = await chat_with_tools(
            messages,
            tools=tools if tools else None,
            force_tool="search_knowledge_base",
        )

        print("=== 第一次调用结果 ===")
        print("tool_calls:", result.get("tool_calls"))
        print("content:", result.get("content"))

        # 初始化检索结果
        retrieval_chunks = []

        # 如果模型要求调用工具
        if result["tool_calls"]:
            tool_call = result["tool_calls"][0]
            tool_name = tool_call.function.name

            print("=== 准备处理工具调用 ===")
            print("tool_name:", tool_name)

            # 处理知识库检索工具
            if tool_name == "search_knowledge_base":
                # 执行真实检索
                print("=== 第二次调用的 messages ===")
                import json
                print(json.dumps(messages, ensure_ascii=False, default=str, indent=2))
                # 解析工具调用参数
                args = json.loads(tool_call.function.arguments or "{}")
                # 获取查询词
                query = args.get("query", message)

                # 从知识库检索
                retrieval_chunks = await self.retrieval_service.search(
                    db,
                    query=query,
                    limit=5,
                    knowledge_base_id=knowledge_base_id
                )

                # 把检索结果格式化成工具返回值
                tool_result = self.context_builder.build(
                    query=query,
                    chunks=retrieval_chunks,
                    max_chunks=5,
                    min_score=0.55
                ) or "未找到相关内容"

                # 把工具调用和结果加入消息
                # messages.append({
                #     "role": "assistant",
                #     "content": None,
                #     "tool_calls": [tool_call],
                # })
                # messages.append({
                #     "role": "tool",
                #     "tool_call_id": tool_call.id,
                #     "content": tool_result,
                # })

                print("=== 开始 append 工具消息 ===")
                messages.append({
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [tool_call],
                })
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": str(tool_result),
                })
                print("=== append 完成，当前 messages 长度 ===")
                print(len(messages))

                # 第二次调用生成最终回答
                final_result = await chat_with_tools(messages)
                content = final_result["content"] or ""
            else:
                # 处理其他工具（比如获取时间）
                tool = tool_registry.get(tool_name)
                if tool:
                    # 执行工具函数
                    tool_result = tool.func()
                    # 把工具调用和结果加入消息
                    messages.append({
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [tool_call],
                    })
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": str(tool_result),
                    })

                    final_result = await chat_with_tools(messages)
                    content = final_result["content"] or ""
                # 如果工具不存在
                else:
                    content = result["content"] or ""
        # 没有工具调用
        else:
            content = result["content"] or ""

        # 返回最终回答和检索结果
        return content, retrieval_chunks

    async def chat_stream(
        self,
        db: Session,
        message: str,
        history: list[ChatMessage],
        knowledge_base_id: int | None = None,
    ):
        retrieval_chunks = await self.retrieval_service.search(
            db,
            query=message,
            limit=5,
            knowledge_base_id=knowledge_base_id
        )

        rag_context = self.context_builder.build(
            query=message,
            chunks=retrieval_chunks,
            max_chunks=5,
            min_score=0.55
        )

        default_prompt = get_default_prompt(db)
        if default_prompt is None:
            raise ValueError("默认 Prompt 不存在")

        messages = self.prompt_builder.build_rag_messages(
            system_prompt=default_prompt.content,
            history=history,
            rag_context=rag_context
        )

        # 先返回引用信息（JSON 字符串）
        import json
        references_data = [
            {
                "chunk_id": c.chunk_id,
                "document_name": c.document_name,
                "knowledge_base_name": c.knowledge_base_name,
                "chunk_index": c.chunk_index,
                "score": c.score,
                "content": c.content,
            }
            for c in retrieval_chunks
        ]
        yield f"[REFERENCES]{json.dumps(references_data, ensure_ascii=False)}\n[ANSWER]\n"

        # 工具调用逻辑（非流式先拿结果）
        tools = tool_registry.list_tools()
        result = await chat_with_tools(messages, tools=tools if tools else None)

        if result["tool_calls"]:
            tool_call = result["tool_calls"][0]
            tool = tool_registry.get(tool_call.function.name)
            if tool:
                tool_result = tool.func()
                messages.append({
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [tool_call],
                })
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": str(tool_result),
                })
                # 第二次调用用流式输出最终回答
                async for chunk in chat_stream(messages):
                    yield chunk
                return
    
        # 没有工具调用 直接流式返回回答
        async for chunk in chat_stream(messages):
            yield chunk