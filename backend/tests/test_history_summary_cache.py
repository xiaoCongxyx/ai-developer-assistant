import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from app.schemas.chat import ChatMessage
from app.services.chat_service import ChatService
from app.services.prompt_builder import PromptBuilder


class TestHistorySummaryCache(unittest.IsolatedAsyncioTestCase):
    async def test_reuses_cached_summary_without_llm(self):
        service = ChatService(PromptBuilder())
        history = [ChatMessage(role="user", content=f"u{i}") for i in range(5)]
        conv = MagicMock()
        conv.summary = "已缓存的摘要"
        db = MagicMock()
        db.get.return_value = conv

        with patch("app.services.chat_service.settings") as mock_settings:
            mock_settings.CHAT_HISTORY_MAX_MESSAGES = 2
            with patch(
                "app.services.chat_service.summarize_omitted_history",
                new_callable=AsyncMock,
            ) as mock_summarize:
                result = await service._history_summary_if_needed(
                    history, db=db, conversation_id=1,
                )

        self.assertEqual(result, "已缓存的摘要")
        mock_summarize.assert_not_awaited()
        db.commit.assert_not_called()

    async def test_writes_summary_when_missing(self):
        service = ChatService(PromptBuilder())
        history = [ChatMessage(role="user", content=f"u{i}") for i in range(5)]
        conv = MagicMock()
        conv.summary = None
        db = MagicMock()
        db.get.return_value = conv

        with patch("app.services.chat_service.settings") as mock_settings:
            mock_settings.CHAT_HISTORY_MAX_MESSAGES = 2
            with patch(
                "app.services.chat_service.summarize_omitted_history",
                new_callable=AsyncMock,
                return_value="新摘要",
            ) as mock_summarize:
                result = await service._history_summary_if_needed(
                    history, db=db, conversation_id=1,
                )

        self.assertEqual(result, "新摘要")
        mock_summarize.assert_awaited_once()
        self.assertEqual(conv.summary, "新摘要")
        db.commit.assert_called_once()
