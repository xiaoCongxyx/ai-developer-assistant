from app.schemas.tool import Tool
from app.models.document import Document
from app.core.config import settings
from app.core.database import SessionLocal
from sqlalchemy import select
from app.providers.llm import chat
import asyncio

class ToolRegistry:
    """工具注册表"""


    def __init__(self):
        self.tools: dict[str, Tool] = {}

    # 注册工具
    def register(self, tool: Tool):
        self.tools[tool.name] = tool

    # 获取工具
    def get(self, name: str) -> Tool | None:
        return self.tools.get(name)

    # 列出所有工具
    def list_tools(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            # 遍历工具列表，返回工具名称、描述和参数
            for tool in self.tools.values()
        ]

# 全局工具注册表实例
tool_registry = ToolRegistry()



from datetime import datetime


def get_current_time() -> str:
    """获取当前时间"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# 注册工具
tool_registry.register(
    Tool(
        name="get_current_time",
        description="获取当前的日期和时间",
        parameters={
            "type": "object",
            "properties": {},
            "required": [],
        },
        func=get_current_time,
    )
)


# ========== 知识库检索工具 ==========
# 说明：
# 工具函数本身不持有 RetrievalService，
# 而是通过全局变量（或后续可改为依赖注入容器）获取。
# 这样可以在应用启动时注入真实服务，测试时注入 mock。
_retrieval_service = None   # 全局持有 RetrievalService 实例

def set_retrieval_service(service):
    """
    注入 RetrievalService。
    在应用启动或 ChatService 初始化时调用一次。
    """
    global _retrieval_service
    _retrieval_service = service

async def search_knowledge_base(query: str, knowledge_base_id: int | None = None) -> str:
    """
    真实检索知识库。
    
    流程：
    1. 检查 RetrievalService 是否已注入
    2. 创建独立数据库会话
    3. 调用检索服务获取相关片段
    4. 将结果格式化为模型可读的文本
    返回：
        {
            "content": str,          # 给模型看的文本
            "references": list       # 给前端用的结构化引用
        }
    """
    
    if _retrieval_service is None:
        return {"content": "检索服务未初始化，无法搜索知识库", "references": []}

    # 工具函数内部自己管理数据库会话
    # 和 list_documents 的做法保持一致
    db = SessionLocal()
    try:
        # 调用真实检索
        chunks = await _retrieval_service.search(
            db=db,
            query=query,
            limit=settings.RETRIEVAL_TOP_K,
            knowledge_base_id=knowledge_base_id,
            score_threshold=None  # 使用 RetrievalService 内部的相对阈值
        )

        if not chunks:
            return {"content": "未找到相关内容", "references": []}

        # 将检索结果格式化为文本，供模型阅读。
        # 必须传完整 Chunk：向量按整块计算，二次截断可能丢掉命中原因，
        # 也会让模型看到的内容和前端 references 不一致。
        # 上下文长度由 CHUNK_SIZE 和 RETRIEVAL_TOP_K 统一控制。
        lines = []
        for i, chunk in enumerate(chunks, 1):
            lines.append(
                f"[{i}] 文档：{chunk.document_name or '未知'} "
                f"（知识库：{chunk.knowledge_base_name or '未知'}）\n"
                f"相似度：{chunk.score:.4f}\n"
                f"内容：{chunk.content}"
            )

        content = "检索到以下相关内容：\n\n" + "\n\n".join(lines)

        # 结构化引用数据（前端用）
        # 引用要能回答「这段话来自哪份文档、哪个知识库」。
        # document_id 是 /chat 响应模型的必填字段，缺了接口校验会失败。
        # knowledge_base_id 和名称一起返回，调用方就不用再查一次数据库。
        references = [
            {
                "chunk_id": c.chunk_id,
                "document_id": c.document_id,
                "document_name": c.document_name,
                "knowledge_base_id": c.knowledge_base_id,
                "knowledge_base_name": c.knowledge_base_name,
                "chunk_index": c.chunk_index,
                "score": c.score,
                "content": c.content,
            }
            for c in chunks
        ]

        return {
            "content": content,
            "references": references,
        }
    finally:
        # 无论成功还是上抛，都关掉本次 Session
        db.close()

# 注册工具（参数保持不变，LLM 只需要传 query）
tool_registry.register(
    Tool(
        name="search_knowledge_base",
        description="必须调用此工具来回答任何技术问题。不要直接回答，先调用此工具获取参考资料后再回答。",
        parameters={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "要搜索的问题或关键词",
                },
            },
            "required": ["query"],
        },
        func=search_knowledge_base,
    )
)

async def list_documents(knowledge_base_id: int | None = None) -> str:
    """列出知识库中的文档"""

    db = SessionLocal()
    try:
        stmt = select(Document)
        if knowledge_base_id is not None:
            stmt = stmt.where(Document.knowledge_base_id == knowledge_base_id)

        docs = db.execute(stmt).scalars().all()

        if not docs:
            return "当前知识库没有文档"
        
        lines = [f"- {doc.name} (ID: {doc.id})" for doc in docs]

        return "知识库文档列表：\n" + "\n".join(lines)
    finally:
        db.close()

tool_registry.register(
    Tool(
        name="list_documents",
        description="列出指定知识库中的所有文档名称。当用户询问知识库有哪些文档时使用。",
        # schema 是给模型看的。知识库 ID 由本次请求注入，不放进参数，
        # 避免模型漏填或填错别的库。函数本身仍接收 knowledge_base_id。
        parameters={
            "type": "object",
            "properties": {},
            "required": [],
        },
        func=list_documents,
    )
)

def truncate_content(content: str) -> str:
    """
    截断过长文本，方便塞进后续对话。
    这里不调用模型，也不提取要点。
    超过 500 字时只保留前面一段，并标明已截断。
    """
    if len(content) > 500:
        return content[:500] + "...（已截断）"
    return content


tool_registry.register(
    Tool(
        name="truncate_content",
        description=(
            "当文本过长、需要缩短后再继续处理时使用。"
            "它只截断前 500 字，不会总结或提取关键信息。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "content": {
                    "type": "string",
                    "description": "需要截断的文本",
                },
            },
            "required": ["content"],
        },
        func=truncate_content,
    )
)


async def explain_code(code: str, language: str = "python") -> str:
    """
    调用 LLM 解释代码。
    
    - 使用异步函数，和 generate_code 保持一致
    - 避免在异步环境里使用 asyncio.run
    - 对空代码做基本校验
    """
    if not code.strip():
        return "没有提供代码"

    messages = [
        {
            "role": "system",
            "content": f"你是一个专业的 {language} 代码解释助手。请用清晰、简洁的语言解释下面的代码功能，重点说明它做了什么、关键逻辑是什么。"
        },
        {
            "role": "user",
            "content": f"请解释这段 {language} 代码：\n\n```{language}\n{code}\n```"
        }
    ]

    try:
        return await chat(messages)
    except Exception as e:
        return f"代码解释失败：{str(e)}"


tool_registry.register(
    Tool(
        name="explain_code",
        description=(
            "当用户要求解释、分析、讲解某段代码的功能、逻辑、作用时使用此工具。"
            "用户消息中通常会包含代码片段，或明确说「解释这段代码」「这段代码是做什么的」。"
            "不要在用户只是普通聊天或提问知识点时调用。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "需要解释的代码片段"},
                "language": {"type": "string", "description": "编程语言，如 python、typescript、javascript"}
            },
            "required": ["code"]
        },
        func=explain_code,
    )
)

async def generate_code(requirement: str, language: str = "python") -> str:
    """
    根据用户需求生成代码。
    
    - 工具函数保持单一职责，只负责调用 LLM 生成代码
    - 参数做了基本校验，避免空需求
    - 使用异步函数，方便后续统一超时控制
    """
    if not requirement.strip():
        return "请提供具体的代码需求"

    messages = [
        {
            "role": "system",
            "content": f"你是一个专业的 {language} 代码生成助手。请只返回可运行的代码，不要多余解释。"
        },
        {
            "role": "user",
            "content": f"请用 {language} 实现以下需求：\n\n{requirement}"
        }
    ]

    try:
        return await chat(messages)
    except Exception as e:
        return f"代码生成失败：{str(e)}"


tool_registry.register(
    Tool(
        name="generate_code",
        description=(
            "当用户明确要求生成、编写、写一段代码、实现某个功能的代码时使用此工具。"
            "用户消息中通常会包含「帮我写」「生成一段」「实现一个」等明确生成代码的意图。"
            "不要在用户只是提问概念或解释代码时调用。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "requirement": {
                    "type": "string",
                    "description": "用户的代码需求描述",
                },
                "language": {
                    "type": "string",
                    "description": "目标编程语言，如 python、typescript、javascript",
                },
            },
            "required": ["requirement"],
        },
        func=generate_code,
    )
)