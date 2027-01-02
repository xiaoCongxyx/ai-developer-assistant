import unittest
from unittest.mock import AsyncMock, patch

from app.services.tools import tool_registry


class TestToolCalling(unittest.TestCase):
    """
    工具调用基础测试。

    目的：
    1. 验证工具注册表能正确返回工具列表
    2. 验证已注册的工具可以被调用
    3. 为后续面试讲解提供可运行的示例
    """

    def test_list_tools(self):
        """验证工具注册表能返回工具列表"""
        tools = tool_registry.list_tools()

        # 至少应该有我们注册的几个工具
        self.assertGreater(len(tools), 0)

        # 检查工具格式是否符合 OpenAI 兼容格式
        tool = tools[0]
        self.assertEqual(tool["type"], "function")
        self.assertIn("function", tool)
        self.assertIn("name", tool["function"])
        self.assertIn("description", tool["function"])
        self.assertIn("parameters", tool["function"])

        print(f"\n已注册工具数量: {len(tools)}")
        for t in tools:
            print(f"  - {t['function']['name']}: {t['function']['description'][:50]}...")

    def test_get_current_time(self):
        """验证 get_current_time 工具可被调用"""
        tool = tool_registry.get("get_current_time")
        self.assertIsNotNone(tool)

        result = tool.func()
        self.assertIsInstance(result, str)
        self.assertGreater(len(result), 0)

        print(f"\nget_current_time 返回: {result}")

    def test_explain_code(self):
        """验证 explain_code 工具存在（不实际调用 LLM）"""
        tool = tool_registry.get("explain_code")
        self.assertIsNotNone(tool)

        # 只检查工具存在，不调用（避免测试依赖外部 API）
        self.assertEqual(tool.name, "explain_code")
        print(f"\nexplain_code 工具已注册: {tool.description}")


if __name__ == "__main__":
    unittest.main()