from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.chat_service import execute_registered_tool
from app.services.tools import tool_registry

router = APIRouter(prefix="/tools", tags=["tools"])

# 列表接口和执行接口共用这份名单，避免前后端各写一份。
# list_documents 自己管数据库会话，不传 knowledge_base_id 时列出全部文档。
# search_knowledge_base 还要处理查询词和库范围，下一步再接。
_TRYABLE_TOOLS = {
    "get_current_time",
    "truncate_content",
    "explain_code",
    "generate_code",
    "list_documents",
}


@router.get("")
async def list_tools():
    """
    返回当前进程已注册的工具列表。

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
                "parameters": item["function"].get("parameters", {}),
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
async def execute_tool(request: ToolExecuteRequest):
    """
    试跑一个已注册工具。

    和聊天共用 execute_registered_tool。
    这里不注入 knowledge_base_id，也不开启工作流。
    """
    if request.name not in _TRYABLE_TOOLS:
        raise HTTPException(
            status_code=400,
            detail=f"当前只支持试跑：{', '.join(sorted(_TRYABLE_TOOLS))}",
        )
    if tool_registry.get(request.name) is None:
        raise HTTPException(status_code=404, detail="工具不存在")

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
