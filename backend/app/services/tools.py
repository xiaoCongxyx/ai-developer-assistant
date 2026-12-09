from app.schemas.tool import Tool
from app.models.document import Document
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

async def search_knowledge_base(query: str, knowledge_base_id: int | None = None) -> str:
    """搜索知识库（示例实现，实际需要注入 RetrievalService）"""
    # 这里先返回模拟结果，后续再接入真实检索
    return f"已搜索知识库，查询内容：{query}，知识库ID：{knowledge_base_id}"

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
        parameters={
            "type": "object",
            "properties": {
                "knowledge_base_id": {
                    "type": "integer",
                    "description": "知识库ID，可选",
                },
            },
            "required": [],
        },
        func=list_documents,
    )
)

def summarize_content(content: str) -> str:
    """对内容进行简单总结（示例实现）"""
    # 实际项目中可以调用 LLM 做总结
    # 这里先做简单截断作为示例
    if len(content) > 500:
        return content[:500] + "...（已截断）"
    return content


tool_registry.register(
    Tool(
        name="summarize_content",
        description="对检索到的内容进行总结，提取关键信息",
        parameters={
            "type": "object",
            "properties": {
                "content": {
                    "type": "string",
                    "description": "需要总结的内容",
                },
            },
            "required": ["content"],
        },
        func=summarize_content,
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