"""上传接口：入队失败时撤销已创建的文档和文件。"""

import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_db, get_redis_client
from app.api.document import router as document_router
from app.models.user import User


def _document() -> SimpleNamespace:
    now = datetime.now(timezone.utc)
    return SimpleNamespace(
        id=11,
        knowledge_base_id=1,
        name="guide.txt",
        file_type="txt",
        file_path="guide.txt",
        file_size=12,
        status="pending",
        error_message="",
        created_at=now,
        updated_at=now,
        processed_at=None,
    )


class TestDocumentUploadApi(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(document_router)
        self.redis_client = MagicMock()
        self.db = MagicMock()
        self.db.execute.return_value.scalar_one_or_none.return_value = None
        fake_user = MagicMock(spec=User)

        self.app.dependency_overrides[get_redis_client] = lambda: self.redis_client
        self.app.dependency_overrides[get_current_user] = lambda: fake_user
        self.app.dependency_overrides[get_db] = lambda: self.db
        self.client = TestClient(self.app)

    def tearDown(self):
        self.app.dependency_overrides.clear()

    @patch("app.api.document._require_owned_knowledge_base")
    @patch("app.api.document._cleanup_file")
    @patch("app.api.document.enqueue_document_job")
    @patch("app.api.document.create_document")
    @patch("app.api.document.hashlib.sha256")
    @patch("app.api.document.get_storage_path")
    @patch("app.api.document.save_upload_file")
    @patch("app.api.document.validate_file_size")
    @patch("app.api.document.validate_file_extension")
    def test_enqueue_failure_deletes_created_document(
        self,
        _mock_ext: MagicMock,
        _mock_size: MagicMock,
        mock_save: MagicMock,
        mock_storage: MagicMock,
        mock_hash: MagicMock,
        mock_create: MagicMock,
        mock_enqueue: MagicMock,
        mock_cleanup: MagicMock,
        _mock_owned: MagicMock,
    ):
        mock_save.return_value = ("guide.txt", 12)
        storage_path = MagicMock()
        storage_path.read_bytes.return_value = b"hello"
        mock_storage.return_value = storage_path
        mock_hash.return_value.hexdigest.return_value = "abc"
        created = _document()
        mock_create.return_value = created
        mock_enqueue.side_effect = RuntimeError("redis down")

        response = self.client.post(
            "/knowledge-bases/1/documents/upload",
            files={"file": ("guide.txt", b"hello", "text/plain")},
        )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()["detail"], "文档已保存但入队失败，请重新上传")
        self.db.delete.assert_called_once_with(created)
        self.db.commit.assert_called()
        mock_cleanup.assert_called_once_with("guide.txt")
