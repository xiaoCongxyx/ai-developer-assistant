from app.schemas.tool import Tool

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