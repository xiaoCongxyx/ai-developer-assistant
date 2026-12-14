from fastapi import APIRouter

from app.services.tools import tool_registry

router = APIRouter(prefix="/tools", tags=["tools"])

@router.get("")
async def list_tools():
    """
    返回当前进程已注册的工具列表。

    Agent 页先用这份清单展示能力。
    这里不执行工具，只读 schema。
    """
    tools = tool_registry.list_tools()
    return {
        "success": True,
        "tools": [
            {
                "name": item["function"]["name"], # 工具名称
                "description": item["function"].get("description", ""), # 工具描述
                "parameters": item["function"].get("parameters", {}), # 工具参数
            }
            for item in tools
        ],
    }