import unittest
from unittest.mock import AsyncMock, patch

from app.schemas.chat import ChatMessage
from app.services.history_summary import summarize_omitted_history


class TestHistorySummary(unittest.IsolatedAsyncioTestCase):
    async def test_empty_omitted_returns_empty(self):
        result = await summarize_omitted_history([])
        self.assertEqual(result, "")

    async def test_returns_llm_summary(self):
        omitted = [
            ChatMessage(role="user", content="我们用 Python"),
            ChatMessage(role="assistant", content="好的"),
        ]
        with patch(
            "app.services.history_summary.chat",
            new_callable=AsyncMock,
            return_value="  用户约定使用 Python。  ",
        ) as mock_chat:
            result = await summarize_omitted_history(omitted)

        self.assertEqual(result, "用户约定使用 Python。")
        mock_chat.assert_awaited_once()

    async def test_llm_failure_returns_empty(self):
        omitted = [ChatMessage(role="user", content="hi")]
        with patch(
            "app.services.history_summary.chat",
            new_callable=AsyncMock,
            side_effect=RuntimeError("llm down"),
        ):
            result = await summarize_omitted_history(omitted)
        self.assertEqual(result, "")
