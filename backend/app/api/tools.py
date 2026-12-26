from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from redis import Redis

from app.api.deps import get_current_user, get_redis_client
from app.core.rate_limit import consume_chat_quota
from app.models.user import User
from app.services.chat_service import execute_registered_tool
from app.services.tools import tool_registry

router = APIRouter(prefix="/tools", tags=["tools"])

# 列表接口和执行接口共用这份名单，避免前后端各写一份。
# search_knowledge_base / list_documents 的 knowledge_base_id
# 只在 Agent 列表里补齐，不改注册表，避免聊天模型重新填库 ID。
_TRYABLE_TOOLS = {
    "get_current_time",
    "truncate_content",
    "explain_code",
    "generate_code",
    "list_documents",
    "search_knowledge_base",
}

# 会打模型 / 检索的工具才占聊天限流配额；纯本地轻量工具不计入
_RATE_LIMITED_TOOLS = {
    "explain_code",
    "generate_code",
    "search_knowledge_base",
    "list_documents",
}


def _agent_parameters(name: str, parameters: dict) -> dict:
    """
    给 Agent 页看的参数。

    注册表 schema 仍给模型用。knowledge_base_id 只在控制台出现，
    避免聊天里的模型重新填库 ID。
    """
    if name not in {"search_knowledge_base", "list_documents"}:
        return parameters

    properties = dict(parameters.get("properties") or {})
    properties["knowledge_base_id"] = {
        "type": "integer",
        "description": "可选。知识库 ID；不填则不限制知识库。",
    }
    return {
        "type": "object",
        "properties": properties,
        "required": list(parameters.get("required") or []),
    }


@router.get("")
async def list_tools(_user: User = Depends(get_current_user)):
    """
    返回当前进程已注册的工具列表。

    需要登录，避免未登录枚举可调用工具。
    Agent 页先用这份清单展示能力。
    tryable 表示当前是否允许在 Agent 页试跑。
    """
    tools = tool_registry.list_tools()
    return {
        "success": True,
        "tools": [
            {
                "name": item["function"]["name"],
                "description": item["function"].get("description", ""),
                "parameters": _agent_parameters(
                    item["function"]["name"],
                    item["function"].get("parameters", {}),
                ),
                "tryable": item["function"]["name"] in _TRYABLE_TOOLS,
            }
            for item in tools
        ],
    }


class ToolExecuteRequest(BaseModel):
    """工具执行请求。"""

    name: str = Field(description="注册表中的工具名称")
    arguments: dict = Field(default_factory=dict, description="工具参数")


@router.post("/execute")
async def execute_tool(
    request: ToolExecuteRequest,
    user: User = Depends(get_current_user),
    redis_client: Redis = Depends(get_redis_client),
):
    """
    试跑一个已注册工具。

    需要登录。执行能力按用户开放，避免匿名打到模型/检索。
    和聊天共用 execute_registered_tool。
    检索若带了 knowledge_base_id，直接传给工具；
    不带则搜索全部知识库。这里不做聊天侧的自动注入。
    """
    if request.name not in _TRYABLE_TOOLS:
        raise HTTPException(
            status_code=400,
            detail=f"当前只支持试跑：{', '.join(sorted(_TRYABLE_TOOLS))}",
        )
    if tool_registry.get(request.name) is None:
        raise HTTPException(status_code=404, detail="工具不存在")

    # 轻量工具（时间、截断）不占配额；模型/检索类与 /chat 共用，防刷
    if request.name in _RATE_LIMITED_TOOLS:
        consume_chat_quota(redis_client, user.id)

    content, references = await execute_registered_tool(
        request.name,
        request.arguments,
    )
    return {
        "success": True,
        "name": request.name,
        "content": content,
        "references": references,
    }
