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
