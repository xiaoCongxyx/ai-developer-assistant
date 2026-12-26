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

        # system + 省略说明 + 2 history + current user
        self.assertEqual(len(messages), 5)
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("更早的对话已省略", messages[1]["content"])
        self.assertEqual(messages[2]["content"], "u3")
        self.assertEqual(messages[3]["content"], "u4")
        self.assertEqual(messages[4]["content"], "now")

    def test_no_omit_notice_when_within_limit(self):
        builder = PromptBuilder()
        history = [
            ChatMessage(role="user", content="u0"),
            ChatMessage(role="assistant", content="a0"),
        ]
        with patch("app.services.prompt_builder.settings") as mock_settings:
            mock_settings.CHAT_HISTORY_MAX_MESSAGES = 2
            messages = builder.build_messages("sys", history, "q")
        self.assertEqual(len(messages), 4)  # system + 2 + query
        self.assertTrue(all("更早的对话已省略" not in m["content"] for m in messages))

    def test_uses_history_summary_when_truncated(self):
        builder = PromptBuilder()
        history = [ChatMessage(role="user", content=f"u{i}") for i in range(5)]
        with patch("app.services.prompt_builder.settings") as mock_settings:
            mock_settings.CHAT_HISTORY_MAX_MESSAGES = 2
            messages = builder.build_messages(
                "sys",
                history,
                "now",
                history_summary="用户约定用 Python",
            )
        joined = "\n".join(m["content"] for m in messages)
        self.assertIn("用户约定用 Python", joined)
        self.assertNotIn("更早的对话已省略", joined)

    def test_empty_summary_falls_back_to_omit_notice(self):
        builder = PromptBuilder()
        history = [ChatMessage(role="user", content=f"u{i}") for i in range(5)]
        with patch("app.services.prompt_builder.settings") as mock_settings:
            mock_settings.CHAT_HISTORY_MAX_MESSAGES = 2
            messages = builder.build_messages("sys", history, "now", history_summary="  ")
        self.assertIn("更早的对话已省略", messages[1]["content"])

    def test_zero_means_no_truncate(self):
        builder = PromptBuilder()
        history = [ChatMessage(role="user", content="a"), ChatMessage(role="assistant", content="b")]
        with patch("app.services.prompt_builder.settings") as mock_settings:
            mock_settings.CHAT_HISTORY_MAX_MESSAGES = 0
            messages = builder.build_messages("sys", history, "q")
        self.assertEqual(len(messages), 4)  # system + 2 + query
        self.assertTrue(all("更早的对话已省略" not in m["content"] for m in messages))
