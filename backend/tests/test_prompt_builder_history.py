import unittest
from unittest.mock import patch

from app.schemas.chat import ChatMessage
from app.services.prompt_builder import PromptBuilder


class TestPromptBuilderHistory(unittest.TestCase):
    def test_keeps_only_recent_messages(self):
        builder = PromptBuilder()
        history = [
            ChatMessage(role="user", content=f"u{i}")
            for i in range(5)
        ]
        with patch("app.services.prompt_builder.settings") as mock_settings:
            mock_settings.CHAT_HISTORY_MAX_MESSAGES = 2
            messages = builder.build_messages(
                system_prompt="sys",
                history=history,
                query="now",
            )

        # system + 2 history + current user
        self.assertEqual(len(messages), 4)
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[1]["content"], "u3")
        self.assertEqual(messages[2]["content"], "u4")
        self.assertEqual(messages[3]["content"], "now")

    def test_zero_means_no_truncate(self):
        builder = PromptBuilder()
        history = [ChatMessage(role="user", content="a"), ChatMessage(role="assistant", content="b")]
        with patch("app.services.prompt_builder.settings") as mock_settings:
            mock_settings.CHAT_HISTORY_MAX_MESSAGES = 0
            messages = builder.build_messages("sys", history, "q")
        self.assertEqual(len(messages), 4)  # system + 2 + query
