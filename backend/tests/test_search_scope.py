import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from app.services.chat_service import (
    ChatService,
    execute_registered_tool,
    inject_knowledge_base_id,
    merge_references,
    message_needs_code_tool,
    parse_tool_arguments,
)
from app.services.tools import search_knowledge_base, set_retrieval_service
from app.services import tools as tools_module


class TestInjectKnowledgeBaseId(unittest.TestCase):
    """请求里的知识库 ID 只注入检索工具，不改其他工具的参数。"""

    def test_injects_request_id_for_search_tool(self):
        args = inject_knowledge_base_id(
            "search_knowledge_base",
            {"query": "类型系统"},
            14,
        )

        self.assertEqual(args["query"], "类型系统")
        self.assertEqual(args["knowledge_base_id"], 14)

    def test_request_id_overrides_model_supplied_id(self):
        # 模型即使多填了一个 ID，也以本次请求为准。
        args = inject_knowledge_base_id(
            "search_knowledge_base",
            {"query": "类型系统", "knowledge_base_id": 1},
            14,
        )

        self.assertEqual(args["knowledge_base_id"], 14)

    def test_missing_request_id_keeps_current_scope(self):
        original = {"query": "类型系统"}
        args = inject_knowledge_base_id(
            "search_knowledge_base",
            original,
            None,
        )

        self.assertIs(args, original)
        self.assertNotIn("knowledge_base_id", args)

    def test_other_tools_are_unchanged(self):
        original = {"code": "print(1)"}
        args = inject_knowledge_base_id("explain_code", original, 14)

        self.assertIs(args, original)

    def test_list_documents_receives_request_id(self):
        args = inject_knowledge_base_id("list_documents", {}, 14)

        self.assertEqual(args["knowledge_base_id"], 14)

    def test_request_id_overrides_model_id_for_list_documents(self):
        args = inject_knowledge_base_id(
            "list_documents",
            {"knowledge_base_id": 1},
            14,
        )

        self.assertEqual(args["knowledge_base_id"], 14)

    def test_merge_references_keeps_the_first_chunk(self):
        current = [{"chunk_id": 1, "content": "先出现"}]
        incoming = [
            {"chunk_id": 1, "content": "重复"},
            {"chunk_id": 2, "content": "新片段"},
        ]

        merged = merge_references(current, incoming)

        self.assertEqual([item["chunk_id"] for item in merged], [1, 2])
        self.assertEqual(merged[0]["content"], "先出现")


class TestSearchKnowledgeBaseScope(unittest.IsolatedAsyncioTestCase):
    """search_knowledge_base 把知识库 ID 原样交给检索服务。"""

    def setUp(self):
        self._previous_retrieval = tools_module._retrieval_service

    def tearDown(self):
        tools_module._retrieval_service = self._previous_retrieval

    async def _run_search(self, knowledge_base_id):
        retrieval = MagicMock()
        retrieval.search = AsyncMock(return_value=[])
        set_retrieval_service(retrieval)
        db = MagicMock()

        with patch("app.services.tools.SessionLocal", return_value=db):
            await search_knowledge_base(
                "类型系统",
                knowledge_base_id=knowledge_base_id,
            )

        return retrieval.search.await_args.kwargs

    async def test_passes_knowledge_base_id(self):
        kwargs = await self._run_search(14)

        self.assertEqual(kwargs["query"], "类型系统")
        self.assertEqual(kwargs["knowledge_base_id"], 14)

    async def test_without_id_searches_all_knowledge_bases(self):
        kwargs = await self._run_search(None)

        self.assertIsNone(kwargs["knowledge_base_id"])
    
    async def test_reference_includes_document_and_knowledge_base(self):
        chunk = SimpleNamespace(
            chunk_id=1,
            document_id=29,
            document_name="第一篇",
            knowledge_base_id=14,
            knowledge_base_name="test7",
            chunk_index=0,
            score=0.9,
            content="内容",
        )
        retrieval = MagicMock()
        retrieval.search = AsyncMock(return_value=[chunk])
        set_retrieval_service(retrieval)

        with patch("app.services.tools.SessionLocal", return_value=MagicMock()):
            result = await search_knowledge_base("类型系统", knowledge_base_id=14)

        reference = result["references"][0]
        self.assertEqual(reference["document_id"], 29)
        self.assertEqual(reference["knowledge_base_id"], 14)
        self.assertEqual(reference["chunk_id"], 1)

    async def test_model_context_keeps_full_chunk(self):
        # 答案放在第 300 字之后，防止给模型的内容再次被截断
        answer = "监听端口改为 8080"
        chunk = SimpleNamespace(
            chunk_id=1,
            document_id=29,
            document_name="部署手册",
            knowledge_base_id=14,
            knowledge_base_name="运维",
            chunk_index=0,
            score=0.9,
            content="前" * 400 + answer,
        )
        retrieval = MagicMock()
        retrieval.search = AsyncMock(return_value=[chunk])
        set_retrieval_service(retrieval)

        with patch("app.services.tools.SessionLocal", return_value=MagicMock()):
            result = await search_knowledge_base("端口是多少", knowledge_base_id=14)

        # 模型读到的正文和前端引用保持一致
        self.assertIn(answer, result["content"])
        self.assertEqual(result["references"][0]["content"], chunk.content)


def _tool_call(name: str, arguments: dict):
    return SimpleNamespace(
        id="call_1",
        function=SimpleNamespace(
            name=name,
            arguments=json.dumps(arguments),
        ),
    )


class TestChatInjectsSearchScope(unittest.IsolatedAsyncioTestCase):
    """聊天主路径执行检索工具时，带上本次请求的知识库 ID。"""

    def setUp(self):
        self._previous_retrieval = tools_module._retrieval_service

    def tearDown(self):
        tools_module._retrieval_service = self._previous_retrieval

    def _service(self, retrieval):
        prompt_builder = MagicMock()
        prompt_builder.build_messages.return_value = [
            {"role": "user", "content": "类型系统"}
        ]
        return ChatService(prompt_builder)

    def _patches(self, service, chat_with_tools):
        return (
            patch(
                "app.services.chat_service.get_default_prompt",
                return_value=SimpleNamespace(content="system"),
            ),
            patch(
                "app.services.chat_service.chat_with_tools",
                side_effect=chat_with_tools,
            ),
            patch(
                "app.services.chat_service.chat",
                new=AsyncMock(return_value="回答"),
            ),
            patch("app.services.tools.SessionLocal", return_value=MagicMock()),
            patch.object(
                service,
                "_judge_need_search",
                new=AsyncMock(return_value=True),
            ),
            patch.object(
                service,
                "_judge_search_enough",
                new=AsyncMock(return_value=True),
            ),
        )

    async def _fake_model(self, tool_call):
        calls = {"n": 0}

        async def chat_with_tools(messages, tools=None, force_tool=None):
            calls["n"] += 1
            if calls["n"] == 1:
                return {"tool_calls": [tool_call], "content": None}
            return {"tool_calls": None, "content": None}

        return chat_with_tools

    async def test_chat_passes_request_knowledge_base_id(self):
        retrieval = MagicMock()
        retrieval.search = AsyncMock(return_value=[])
        set_retrieval_service(retrieval)
        service = self._service(retrieval)
        tool_call = _tool_call("search_knowledge_base", {"query": "类型系统"})
        chat_with_tools = await self._fake_model(tool_call)

        patches = self._patches(service, chat_with_tools)
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5]:
            await service.chat(
                MagicMock(),
                "类型系统",
                [],
                knowledge_base_id=14,
            )

        self.assertEqual(
            retrieval.search.await_args.kwargs["knowledge_base_id"],
            14,
        )

    async def test_chat_without_id_keeps_unscoped_search(self):
        retrieval = MagicMock()
        retrieval.search = AsyncMock(return_value=[])
        set_retrieval_service(retrieval)
        service = self._service(retrieval)
        tool_call = _tool_call("search_knowledge_base", {"query": "类型系统"})
        chat_with_tools = await self._fake_model(tool_call)

        patches = self._patches(service, chat_with_tools)
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5]:
            await service.chat(
                MagicMock(),
                "类型系统",
                [],
                knowledge_base_id=None,
            )

        self.assertIsNone(
            retrieval.search.await_args.kwargs["knowledge_base_id"]
        )

    async def test_stream_passes_request_knowledge_base_id(self):
        retrieval = MagicMock()
        retrieval.search = AsyncMock(return_value=[])
        set_retrieval_service(retrieval)
        service = self._service(retrieval)
        tool_call = _tool_call("search_knowledge_base", {"query": "类型系统"})
        chat_with_tools = await self._fake_model(tool_call)

        async def empty_stream(messages):
            yield "回答"

        patches = self._patches(service, chat_with_tools)
        with (
            patches[0],
            patches[1],
            patches[2],
            patches[3],
            patches[4],
            patches[5],
            patch("app.services.chat_service.chat_stream", empty_stream),
        ):
            async for _ in service.chat_stream(
                MagicMock(),
                "类型系统",
                [],
                knowledge_base_id=14,
            ):
                pass

        self.assertEqual(
            retrieval.search.await_args.kwargs["knowledge_base_id"],
            14,
        )

    async def test_second_search_uses_the_same_tool(self):
        retrieval = MagicMock()
        retrieval.search = AsyncMock(return_value=[])
        set_retrieval_service(retrieval)
        service = self._service(retrieval)
        calls = {"n": 0}

        async def chat_with_tools(messages, tools=None, force_tool=None):
            calls["n"] += 1
            if calls["n"] == 1:
                return {
                    "tool_calls": [_tool_call("search_knowledge_base", {"query": "第一次"})],
                    "content": None,
                }
            if calls["n"] == 3:
                return {
                    "tool_calls": [_tool_call("search_knowledge_base", {"query": "第二次"})],
                    "content": None,
                }
            return {"tool_calls": None, "content": None}

        patches = self._patches(service, chat_with_tools)
        with patches[0], patches[1], patches[2], patches[3], patches[4], patch.object(
            service,
            "_judge_search_enough",
            new=AsyncMock(return_value=False),
        ):
            await service.chat(MagicMock(), "类型系统", [], knowledge_base_id=14)

        queries = [call.kwargs["query"] for call in retrieval.search.await_args_list]
        scopes = [call.kwargs["knowledge_base_id"] for call in retrieval.search.await_args_list]
        self.assertEqual(queries, ["第一次", "第二次"])
        self.assertEqual(scopes, [14, 14])

    async def test_stream_second_search_uses_the_same_tool(self):
        retrieval = MagicMock()
        retrieval.search = AsyncMock(return_value=[])
        set_retrieval_service(retrieval)
        service = self._service(retrieval)
        calls = {"n": 0}

        async def chat_with_tools(messages, tools=None, force_tool=None):
            calls["n"] += 1
            if calls["n"] in (1, 3):
                return {
                    "tool_calls": [_tool_call("search_knowledge_base", {"query": f"第{calls['n']}次"})],
                    "content": None,
                }
            return {"tool_calls": None, "content": None}

        async def empty_stream(messages):
            yield "回答"

        patches = self._patches(service, chat_with_tools)
        with (
            patches[0],
            patches[1],
            patches[2],
            patches[3],
            patches[4],
            patch.object(service, "_judge_search_enough", new=AsyncMock(return_value=False)),
            patch("app.services.chat_service.chat_stream", empty_stream),
        ):
            async for _ in service.chat_stream(MagicMock(), "类型系统", [], knowledge_base_id=14):
                pass

        self.assertEqual(retrieval.search.await_count, 2)

    async def test_stream_second_search_shares_one_assistant_message(self):
        """补检索返回的多个检索调用也要写进同一条 assistant。"""
        retrieval = MagicMock()
        retrieval.search = AsyncMock(return_value=[])
        set_retrieval_service(retrieval)
        service = self._service(retrieval)
        seen = {}
        first = SimpleNamespace(
            id="call_first",
            function=SimpleNamespace(
                name="search_knowledge_base",
                arguments=json.dumps({"query": "第一次"}),
            ),
        )
        second = SimpleNamespace(
            id="call_a",
            function=SimpleNamespace(
                name="search_knowledge_base",
                arguments=json.dumps({"query": "类型系统"}),
            ),
        )
        third = SimpleNamespace(
            id="call_b",
            function=SimpleNamespace(
                name="search_knowledge_base",
                arguments=json.dumps({"query": "类型推导"}),
            ),
        )

        async def chat_with_tools(messages, tools=None, force_tool=None):
            has_tool_result = any(
                isinstance(item, dict) and item.get("role") == "tool" for item in messages
            )
            if force_tool == "search_knowledge_base" and not has_tool_result:
                return {"tool_calls": [first], "content": None}
            if force_tool == "search_knowledge_base":
                return {"tool_calls": [second, third], "content": None}
            return {"tool_calls": None, "content": None}

        async def capture_stream(messages):
            seen["final"] = messages
            yield "回答"

        patches = self._patches(service, chat_with_tools)
        with (
            patches[0],
            patches[1],
            patches[2],
            patches[3],
            patches[4],
            patch.object(service, "_judge_search_enough", new=AsyncMock(return_value=False)),
            patch("app.services.chat_service.chat_stream", capture_stream),
        ):
            async for _ in service.chat_stream(MagicMock(), "类型系统", [], knowledge_base_id=14):
                pass

        assistants = [
            item for item in seen["final"]
            if isinstance(item, dict) and item.get("role") == "assistant"
        ]
        self.assertEqual(len(assistants), 2)
        self.assertEqual([item.id for item in assistants[1]["tool_calls"]], ["call_a", "call_b"])
        tool_messages = [
            item for item in seen["final"]
            if isinstance(item, dict) and item.get("role") == "tool"
        ]
        self.assertEqual(
            [item["tool_call_id"] for item in tool_messages],
            ["call_first", "call_a", "call_b"],
        )

    async def test_chat_second_search_shares_one_assistant_message(self):
        """非流式补检索返回的多个检索调用也要写进同一条 assistant。"""
        retrieval = MagicMock()
        retrieval.search = AsyncMock(return_value=[])
        set_retrieval_service(retrieval)
        service = self._service(retrieval)
        seen = {}
        first = SimpleNamespace(
            id="call_first",
            function=SimpleNamespace(
                name="search_knowledge_base",
                arguments=json.dumps({"query": "第一次"}),
            ),
        )
        second = SimpleNamespace(
            id="call_a",
            function=SimpleNamespace(
                name="search_knowledge_base",
                arguments=json.dumps({"query": "类型系统"}),
            ),
        )
        third = SimpleNamespace(
            id="call_b",
            function=SimpleNamespace(
                name="search_knowledge_base",
                arguments=json.dumps({"query": "类型推导"}),
            ),
        )

        async def chat_with_tools(messages, tools=None, force_tool=None):
            has_tool_result = any(
                isinstance(item, dict) and item.get("role") == "tool" for item in messages
            )
            if force_tool == "search_knowledge_base" and not has_tool_result:
                return {"tool_calls": [first], "content": None}
            if force_tool == "search_knowledge_base":
                return {"tool_calls": [second, third], "content": None}
            return {"tool_calls": None, "content": None}

        async def capture_chat(messages):
            seen["final"] = messages
            return "回答"

        patches = self._patches(service, chat_with_tools)
        with (
            patches[0],
            patches[1],
            patch("app.services.chat_service.chat", capture_chat),
            patches[3],
            patches[4],
            patch.object(service, "_judge_search_enough", new=AsyncMock(return_value=False)),
        ):
            await service.chat(MagicMock(), "类型系统", [], knowledge_base_id=14)

        assistants = [
            item for item in seen["final"]
            if isinstance(item, dict) and item.get("role") == "assistant"
        ]
        self.assertEqual(len(assistants), 2)
        self.assertEqual([item.id for item in assistants[1]["tool_calls"]], ["call_a", "call_b"])
        tool_messages = [
            item for item in seen["final"]
            if isinstance(item, dict) and item.get("role") == "tool"
        ]
        self.assertEqual(
            [item["tool_call_id"] for item in tool_messages],
            ["call_first", "call_a", "call_b"],
        )
        self.assertEqual(retrieval.search.await_count, 3)

    async def test_extra_chance_runs_every_tool_call(self):
        """再给一次机会时，这一轮返回的工具都要写进同一条 assistant。"""
        retrieval = MagicMock()
        retrieval.search = AsyncMock(return_value=[])
        set_retrieval_service(retrieval)
        service = self._service(retrieval)
        seen = {}
        clock = SimpleNamespace(
            id="call_a",
            function=SimpleNamespace(name="get_current_time", arguments="{}"),
        )
        search = SimpleNamespace(
            id="call_b",
            function=SimpleNamespace(
                name="search_knowledge_base",
                arguments=json.dumps({"query": "类型系统"}),
            ),
        )

        async def chat_with_tools(messages, tools=None, force_tool=None):
            return {"tool_calls": [clock, search], "content": None}

        async def capture_chat(messages):
            seen["final"] = messages
            return "回答"

        patches = self._patches(service, chat_with_tools)
        with (
            patches[0],
            patches[1],
            patch("app.services.chat_service.chat", capture_chat),
            patches[3],
            patch.object(service, "_judge_need_search", new=AsyncMock(return_value=False)),
        ):
            await service.chat(MagicMock(), "解释这段代码", [], knowledge_base_id=14)

        assistants = [
            item for item in seen["final"]
            if isinstance(item, dict) and item.get("role") == "assistant"
        ]
        tool_messages = [
            item for item in seen["final"]
            if isinstance(item, dict) and item.get("role") == "tool"
        ]
        self.assertEqual(len(assistants), 1)
        self.assertEqual([item.id for item in assistants[0]["tool_calls"]], ["call_a", "call_b"])
        self.assertEqual([item["tool_call_id"] for item in tool_messages], ["call_a", "call_b"])
        self.assertEqual(retrieval.search.await_count, 1)

    async def test_stream_extra_chance_runs_every_tool_call(self):
        """流式再给一次机会时，同样把这一轮工具写进同一条 assistant。"""
        retrieval = MagicMock()
        retrieval.search = AsyncMock(return_value=[])
        set_retrieval_service(retrieval)
        service = self._service(retrieval)
        seen = {}
        clock = SimpleNamespace(
            id="call_a",
            function=SimpleNamespace(name="get_current_time", arguments="{}"),
        )
        search = SimpleNamespace(
            id="call_b",
            function=SimpleNamespace(
                name="search_knowledge_base",
                arguments=json.dumps({"query": "类型系统"}),
            ),
        )

        async def chat_with_tools(messages, tools=None, force_tool=None):
            return {"tool_calls": [clock, search], "content": None}

        async def capture_stream(messages):
            seen["final"] = messages
            yield "回答"

        patches = self._patches(service, chat_with_tools)
        with (
            patches[0],
            patches[1],
            patches[2],
            patches[3],
            patch.object(service, "_judge_need_search", new=AsyncMock(return_value=False)),
            patch("app.services.chat_service.chat_stream", capture_stream),
        ):
            async for _ in service.chat_stream(MagicMock(), "解释这段代码", [], knowledge_base_id=14):
                pass

        assistants = [
            item for item in seen["final"]
            if isinstance(item, dict) and item.get("role") == "assistant"
        ]
        tool_messages = [
            item for item in seen["final"]
            if isinstance(item, dict) and item.get("role") == "tool"
        ]
        self.assertEqual(len(assistants), 1)
        self.assertEqual([item.id for item in assistants[0]["tool_calls"]], ["call_a", "call_b"])
        self.assertEqual([item["tool_call_id"] for item in tool_messages], ["call_a", "call_b"])

    async def test_stream_parallel_tools_share_one_assistant_message(self):
        """同一轮的多个工具调用要写进同一条 assistant。"""
        retrieval = MagicMock()
        retrieval.search = AsyncMock(return_value=[])
        set_retrieval_service(retrieval)
        service = self._service(retrieval)
        seen = {}

        first = SimpleNamespace(
            id="call_a",
            function=SimpleNamespace(
                name="search_knowledge_base",
                arguments=json.dumps({"query": "类型系统"}),
            ),
        )
        second = SimpleNamespace(
            id="call_b",
            function=SimpleNamespace(
                name="search_knowledge_base",
                arguments=json.dumps({"query": "类型推导"}),
            ),
        )

        async def chat_with_tools(messages, tools=None, force_tool=None):
            # 第一次是强制检索。工具写回后的下一次调用，才能看到消息形状。
            if not any(isinstance(item, dict) and item.get("role") == "tool" for item in messages):
                return {"tool_calls": [first, second], "content": None}
            seen["after_tools"] = messages
            return {"tool_calls": None, "content": None}

        async def empty_stream(messages):
            yield "回答"

        patches = self._patches(service, chat_with_tools)
        with (
            patches[0],
            patches[1],
            patches[2],
            patches[3],
            patches[4],
            patches[5],
            patch("app.services.chat_service.chat_stream", empty_stream),
        ):
            async for _ in service.chat_stream(
                MagicMock(),
                "类型系统",
                [],
                knowledge_base_id=14,
            ):
                pass

        assistants = [
            item for item in seen["after_tools"]
            if isinstance(item, dict) and item.get("role") == "assistant"
        ]
        tool_messages = [
            item for item in seen["after_tools"]
            if isinstance(item, dict) and item.get("role") == "tool"
        ]
        self.assertEqual(len(assistants), 1)
        self.assertEqual(
            [item.id for item in assistants[0]["tool_calls"]],
            ["call_a", "call_b"],
        )
        self.assertEqual(
            [item["tool_call_id"] for item in tool_messages],
            ["call_a", "call_b"],
        )

    async def test_chat_parallel_tools_share_one_assistant_message(self):
        """非流式同一轮的多个工具调用也要写进同一条 assistant。"""
        retrieval = MagicMock()
        retrieval.search = AsyncMock(return_value=[])
        set_retrieval_service(retrieval)
        service = self._service(retrieval)
        seen = {}

        first = SimpleNamespace(
            id="call_a",
            function=SimpleNamespace(
                name="search_knowledge_base",
                arguments=json.dumps({"query": "类型系统"}),
            ),
        )
        second = SimpleNamespace(
            id="call_b",
            function=SimpleNamespace(
                name="search_knowledge_base",
                arguments=json.dumps({"query": "类型推导"}),
            ),
        )

        async def chat_with_tools(messages, tools=None, force_tool=None):
            if not any(isinstance(item, dict) and item.get("role") == "tool" for item in messages):
                return {"tool_calls": [first, second], "content": None}
            seen["after_tools"] = messages
            return {"tool_calls": None, "content": None}

        patches = self._patches(service, chat_with_tools)
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5]:
            await service.chat(MagicMock(), "类型系统", [], knowledge_base_id=14)

        assistants = [
            item for item in seen["after_tools"]
            if isinstance(item, dict) and item.get("role") == "assistant"
        ]
        tool_messages = [
            item for item in seen["after_tools"]
            if isinstance(item, dict) and item.get("role") == "tool"
        ]
        self.assertEqual(len(assistants), 1)
        self.assertEqual(
            [item.id for item in assistants[0]["tool_calls"]],
            ["call_a", "call_b"],
        )
        self.assertEqual(
            [item["tool_call_id"] for item in tool_messages],
            ["call_a", "call_b"],
        )
        self.assertEqual(retrieval.search.await_count, 2)

    async def test_stream_sends_merged_references_once(self):
        first = SimpleNamespace(
            chunk_id=1,
            document_id=29,
            knowledge_base_id=14,
            document_name="第一篇",
            knowledge_base_name="test7",
            chunk_index=0,
            score=0.9,
            content="第一次检索到的内容",
        )
        second = SimpleNamespace(
            chunk_id=2,
            document_id=30,
            knowledge_base_id=14,
            document_name="第二篇",
            knowledge_base_name="test7",
            chunk_index=0,
            score=0.8,
            content="补检索到的内容",
        )
        retrieval = MagicMock()
        retrieval.search = AsyncMock(side_effect=[[first], [second]])
        set_retrieval_service(retrieval)
        service = self._service(retrieval)
        calls = {"n": 0}

        async def chat_with_tools(messages, tools=None, force_tool=None):
            calls["n"] += 1
            if calls["n"] in (1, 3):
                return {
                    "tool_calls": [_tool_call("search_knowledge_base", {"query": "类型系统"})],
                    "content": None,
                }
            return {"tool_calls": None, "content": None}

        async def empty_stream(messages):
            yield "回答"

        patches = self._patches(service, chat_with_tools)
        with (
            patches[0],
            patches[1],
            patches[2],
            patches[3],
            patches[4],
            patch.object(service, "_judge_search_enough", new=AsyncMock(return_value=False)),
            patch("app.services.chat_service.chat_stream", empty_stream),
        ):
            pieces = []
            async for piece in service.chat_stream(
                MagicMock(),
                "类型系统",
                [],
                knowledge_base_id=14,
            ):
                pieces.append(piece)

        text = "".join(pieces)
        self.assertEqual(text.count("[REFERENCES]"), 1)
        self.assertEqual(text.count("[ANSWER]"), 1)
        self.assertLess(text.index("[REFERENCES]"), text.index("[ANSWER]"))
        self.assertIn('"chunk_id": 1', text)
        self.assertIn('"chunk_id": 2', text)
        self.assertIn("回答", text.split("[ANSWER]", 1)[1])

    
    async def test_chat_returns_merged_references(self):
        first = SimpleNamespace(
            chunk_id=1,
            document_id=29,
            knowledge_base_id=14,
            document_name="第一篇",
            knowledge_base_name="test7",
            chunk_index=0,
            score=0.9,
            content="第一次检索到的内容",
        )
        second = SimpleNamespace(
            chunk_id=2,
            document_id=30,
            knowledge_base_id=14,
            document_name="第二篇",
            knowledge_base_name="test7",
            chunk_index=0,
            score=0.8,
            content="补检索到的内容",
        )
        retrieval = MagicMock()
        retrieval.search = AsyncMock(side_effect=[[first], [second]])
        set_retrieval_service(retrieval)
        service = self._service(retrieval)
        calls = {"n": 0}

        async def chat_with_tools(messages, tools=None, force_tool=None):
            calls["n"] += 1
            if calls["n"] in (1, 3):
                return {
                    "tool_calls": [_tool_call("search_knowledge_base", {"query": "类型系统"})],
                    "content": None,
                }
            return {"tool_calls": None, "content": None}

        patches = self._patches(service, chat_with_tools)
        with patches[0], patches[1], patches[2], patches[3], patches[4], patch.object(
            service,
            "_judge_search_enough",
            new=AsyncMock(return_value=False),
        ):
            content, references = await service.chat(
                MagicMock(),
                "类型系统",
                [],
                knowledge_base_id=14,
            )

        self.assertEqual(content, "回答")
        self.assertEqual([item["chunk_id"] for item in references], [1, 2])


class TestParseToolArguments(unittest.TestCase):
    """模型给出的工具参数解析失败时，按空参数继续。"""

    def test_valid_object(self):
        self.assertEqual(
            parse_tool_arguments('{"query": "类型系统"}'),
            {"query": "类型系统"},
        )

    def test_invalid_json_and_non_object(self):
        self.assertEqual(parse_tool_arguments("不是 json"), {})
        self.assertEqual(parse_tool_arguments("[1]"), {})
        self.assertEqual(parse_tool_arguments(None), {})
        self.assertEqual(parse_tool_arguments("  "), {})


class TestMessageNeedsCodeTool(unittest.TestCase):
    """再给一次代码工具机会时，两个接口看同一句话。"""

    def test_code_request_gets_another_chance(self):
        self.assertTrue(message_needs_code_tool("解释这段代码"))

    def test_plain_question_does_not(self):
        self.assertFalse(message_needs_code_tool("现在几点"))


class TestExecuteRegisteredTool(unittest.IsolatedAsyncioTestCase):
    """注册表是执行工具的唯一入口。"""

    async def test_string_tool_has_no_references(self):
        content, references = await execute_registered_tool("get_current_time", {})

        self.assertIsInstance(content, str)
        self.assertGreater(len(content), 0)
        self.assertIsNone(references)

    async def test_missing_tool(self):
        content, references = await execute_registered_tool("not_registered", {})

        self.assertEqual(content, "工具不存在")
        self.assertIsNone(references)


class TestChatServiceFactory(unittest.TestCase):
    """每次请求不能重新注入检索服务。"""

    def test_get_chat_service_does_not_replace_retrieval_service(self):
        from app.api.chat import get_chat_service

        with patch("app.api.chat.set_retrieval_service") as setter:
            service = get_chat_service()

        setter.assert_not_called()
        self.assertIsInstance(service, ChatService)
