"""会话 HTTP：依赖覆盖，不连真实 DB。"""

import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.conversation import router as conversation_router
from app.api.deps import get_current_user, get_db
from app.models.user import User


class TestConversationApi(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(conversation_router)
        self.db = MagicMock()
        self.user = MagicMock(spec=User)
        self.user.id = 42
        self.app.dependency_overrides[get_current_user] = lambda: self.user
        self.app.dependency_overrides[get_db] = lambda: self.db
        self.client = TestClient(self.app)

    def tearDown(self):
        self.app.dependency_overrides.clear()

    @patch("app.api.conversation.create_conversation")
    def test_create_uses_jwt_user_id(self, mock_create: MagicMock):
        now = datetime.now(timezone.utc)
        mock_create.return_value = MagicMock(
            id=1,
            user_id=42,
            title="新对话",
            created_at=now,
            updated_at=now,
        )

        response = self.client.post("/conversations", json={"title": "新对话"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["user_id"], 42)
        mock_create.assert_called_once()
        self.assertEqual(mock_create.call_args.kwargs["user_id"], 42)

    @patch("app.api.conversation.list_conversations")
    def test_list_uses_jwt_user_id(self, mock_list: MagicMock):
        mock_list.return_value = []

        response = self.client.get("/conversations")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])
        mock_list.assert_called_once()
        self.assertEqual(mock_list.call_args.kwargs["user_id"], 42)

    @patch("app.api.conversation.add_message")
    def test_add_message_maps_forbidden_to_404(self, mock_add: MagicMock):
        mock_add.side_effect = ValueError("会话不存在或无权访问")

        response = self.client.post(
            "/conversations/9/messages",
            json={"role": "user", "content": "hi"},
        )

        self.assertEqual(response.status_code, 404)

    @patch("app.api.conversation.add_message")
    def test_add_message_maps_bad_role_to_400(self, mock_add: MagicMock):
        mock_add.side_effect = ValueError("role 无效: hacker")

        response = self.client.post(
            "/conversations/9/messages",
            json={"role": "hacker", "content": "x"},
        )

        self.assertEqual(response.status_code, 400)

    @patch("app.api.conversation.delete_conversation")
    def test_delete_returns_204(self, mock_delete: MagicMock):
        response = self.client.delete("/conversations/9")
        self.assertEqual(response.status_code, 204)
        mock_delete.assert_called_once()
        self.assertEqual(mock_delete.call_args.kwargs["user_id"], 42)

    @patch("app.api.conversation.rename_conversation")
    def test_rename_uses_jwt_user_id(self, mock_rename: MagicMock):
        now = datetime.now(timezone.utc)
        mock_rename.return_value = MagicMock(
            id=9,
            user_id=42,
            title="新标题",
            created_at=now,
            updated_at=now,
        )
        response = self.client.patch(
            "/conversations/9",
            json={"title": "新标题"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["title"], "新标题")
        self.assertEqual(mock_rename.call_args.kwargs["user_id"], 42)
