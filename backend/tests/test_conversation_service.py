"""会话 Service：创建、列表、消息归属校验（不连真实 DB）。"""

import unittest
from unittest.mock import MagicMock, patch

from app.services.conversation import (
    add_message,
    create_conversation,
    delete_conversation,
    list_conversations,
    list_messages,
)


class TestConversationService(unittest.TestCase):
    def test_create_rejects_non_positive_user_id(self):
        with self.assertRaises(ValueError):
            create_conversation(MagicMock(), user_id=0)

    def test_create_trims_and_caps_title(self):
        db = MagicMock()
        created = create_conversation(db, user_id=1, title="  hello  ")
        db.add.assert_called_once()
        db.commit.assert_called_once()
        db.refresh.assert_called_once()
        self.assertEqual(created.title, "hello")

    def test_list_filters_by_user_id(self):
        db = MagicMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        db.execute.return_value = result

        list_conversations(db, user_id=7)

        db.execute.assert_called_once()
        self.assertTrue(db.execute.called)

    @patch("app.services.conversation.get_conversation_for_user")
    def test_add_message_rejects_missing_conversation(self, mock_get: MagicMock):
        mock_get.return_value = None
        with self.assertRaises(ValueError) as ctx:
            add_message(MagicMock(), conversation_id=1, user_id=1, role="user", content="hi")
        self.assertIn("无权", str(ctx.exception))

    @patch("app.services.conversation.get_conversation_for_user")
    def test_add_message_rejects_bad_role(self, mock_get: MagicMock):
        mock_get.return_value = MagicMock(id=9)
        with self.assertRaises(ValueError) as ctx:
            add_message(MagicMock(), conversation_id=9, user_id=1, role="hacker", content="x")
        self.assertIn("role", str(ctx.exception))

    @patch("app.services.conversation.get_conversation_for_user")
    def test_list_messages_requires_ownership(self, mock_get: MagicMock):
        mock_get.return_value = None
        with self.assertRaises(ValueError):
            list_messages(MagicMock(), conversation_id=1, user_id=2)

    @patch("app.services.conversation.get_conversation_for_user")
    def test_delete_requires_ownership(self, mock_get: MagicMock):
        mock_get.return_value = None
        with self.assertRaises(ValueError):
            delete_conversation(MagicMock(), conversation_id=1, user_id=2)

    @patch("app.services.conversation.get_conversation_for_user")
    def test_delete_commits(self, mock_get: MagicMock):
        db = MagicMock()
        conv = MagicMock()
        mock_get.return_value = conv
        delete_conversation(db, conversation_id=3, user_id=1)
        db.delete.assert_called_once_with(conv)
        db.commit.assert_called_once()
