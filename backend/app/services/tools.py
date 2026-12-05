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

async def search_knowledge_base(query: str, knowledge_base_id: int | None = None) -> str:
    """搜索知识库（示例实现，实际需要注入 RetrievalService）"""
    # 这里先返回模拟结果，后续再接入真实检索
    return f"已搜索知识库，查询内容：{query}，知识库ID：{knowledge_base_id}"

tool_registry.register(
    Tool(
        name="search_knowledge_base",
        description="当用户的问题涉及项目知识库中的技术内容、文档、代码示例时，必须使用此工具进行检索。不要直接回答，先调用此工具获取参考资料。",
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