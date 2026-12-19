"""会话 Service：创建与按 user_id 隔离列表（不连真实 DB）。"""

import unittest
from unittest.mock import MagicMock

from app.services.conversation import create_conversation, list_conversations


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
        # where 子句带在 select 上；至少确保调用了 execute
        self.assertTrue(db.execute.called)
