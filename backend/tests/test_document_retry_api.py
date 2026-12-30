"""用户重试接口：只允许失败或已完成文档重新入队。"""

import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_db, get_redis_client
from app.api.document import router as document_router
from app.models.user import User


def _document(status: str) -> SimpleNamespace:
    now = datetime.now(timezone.utc)
    return SimpleNamespace(
        id=11,
        knowledge_base_id=1,
        name="guide.pdf",
        file_type="pdf",
        file_path="guide.pdf",
        file_size=12,
        status=status,
        error_message="",
        created_at=now,
        updated_at=now,
        processed_at=None,
    )


class TestDocumentRetryApi(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(document_router)
        self.redis_client = MagicMock()
        self.db = MagicMock()
        fake_user = MagicMock(spec=User)

        self.app.dependency_overrides[get_redis_client] = lambda: self.redis_client
        self.app.dependency_overrides[get_current_user] = lambda: fake_user
        self.app.dependency_overrides[get_db] = lambda: self.db
        self.client = TestClient(self.app)

    def tearDown(self):
        self.app.dependency_overrides.clear()

    @patch("app.api.document._require_owned_knowledge_base")
    @patch("app.api.document.enqueue_document_job")
    @patch("app.api.document.retry_document")
    @patch("app.api.document.get_document")
    def test_completed_document_can_reprocess(
        self,
        mock_get: MagicMock,
        mock_retry: MagicMock,
        mock_enqueue: MagicMock,
        _mock_owned: MagicMock,
    ):
        mock_get.return_value = _document("completed")
        mock_retry.return_value = _document("pending")

        response = self.client.post("/knowledge-bases/1/documents/11/retry")

        self.assertEqual(response.status_code, 200)
        mock_retry.assert_called_once()
        mock_enqueue.assert_called_once()

    @patch("app.api.document._require_owned_knowledge_base")
    @patch("app.api.document.enqueue_document_job")
    @patch("app.api.document.retry_document")
    @patch("app.api.document.get_document")
    def test_processing_document_is_rejected(
        self,
        mock_get: MagicMock,
        mock_retry: MagicMock,
        mock_enqueue: MagicMock,
        _mock_owned: MagicMock,
    ):
        mock_get.return_value = _document("processing")

        response = self.client.post("/knowledge-bases/1/documents/11/retry")

        self.assertEqual(response.status_code, 400)
        self.assertIn("只有失败或已完成的文档可以重新处理", response.json()["detail"])
        mock_retry.assert_not_called()
        mock_enqueue.assert_not_called()

    @patch("app.api.document._require_owned_knowledge_base")
    @patch("app.api.document.enqueue_document_job")
    @patch("app.api.document.retry_document")
    @patch("app.api.document.get_document")
    def test_pending_document_is_rejected(
        self,
        mock_get: MagicMock,
        mock_retry: MagicMock,
        mock_enqueue: MagicMock,
        _mock_owned: MagicMock,
    ):
        mock_get.return_value = _document("pending")

        response = self.client.post("/knowledge-bases/1/documents/11/retry")

        self.assertEqual(response.status_code, 400)
        mock_retry.assert_not_called()
        mock_enqueue.assert_not_called()

    @patch("app.api.document._require_owned_knowledge_base")
    @patch("app.api.document.enqueue_document_job")
    @patch("app.api.document.retry_document")
    @patch("app.api.document.get_document")
    def test_enqueue_failure_restores_completed_status(
        self,
        mock_get: MagicMock,
        mock_retry: MagicMock,
        mock_enqueue: MagicMock,
        _mock_owned: MagicMock,
    ):
        mock_get.return_value = _document("completed")
        pending = _document("pending")
        mock_retry.return_value = pending
        mock_enqueue.side_effect = RuntimeError("redis down")

        response = self.client.post("/knowledge-bases/1/documents/11/retry")

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()["detail"], "文档重新入队失败，请稍后再试")
        self.assertEqual(pending.status, "completed")
        self.db.commit.assert_called()

    @patch("app.api.document._require_owned_knowledge_base")
    @patch("app.api.document.enqueue_document_job")
    @patch("app.api.document.retry_document")
    @patch("app.api.document.get_document")
    def test_failed_document_can_retry(
        self,
        mock_get: MagicMock,
        mock_retry: MagicMock,
        mock_enqueue: MagicMock,
        _mock_owned: MagicMock,
    ):
        mock_get.return_value = _document("failed")
        mock_retry.return_value = _document("pending")

        response = self.client.post("/knowledge-bases/1/documents/11/retry")

        self.assertEqual(response.status_code, 200)
        mock_retry.assert_called_once()
        mock_enqueue.assert_called_once()
