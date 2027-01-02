"""死信重放 HTTP 接口：用依赖覆盖，不连真实 Redis/DB。"""

import unittest
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_db, get_redis_client
from app.api.document_jobs import router as document_jobs_router
from app.models.user import User


class TestDocumentJobsReplayApi(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(document_jobs_router)
        self.redis_client = MagicMock()
        self.db = MagicMock()
        fake_user = MagicMock(spec=User)
        fake_user.id = 3

        self.app.dependency_overrides[get_redis_client] = lambda: self.redis_client
        self.app.dependency_overrides[get_current_user] = lambda: fake_user
        self.app.dependency_overrides[get_db] = lambda: self.db
        self.client = TestClient(self.app)

    def tearDown(self):
        self.app.dependency_overrides.clear()

    @patch("app.api.document_jobs.get_knowledge_base_for_user")
    @patch("app.api.document_jobs.retry_document")
    @patch("app.api.document_jobs.get_document_by_id")
    def test_replay_resets_status_and_enqueues(
        self,
        mock_get_by_id: MagicMock,
        mock_retry: MagicMock,
        mock_get_kb: MagicMock,
    ):
        self.redis_client.lindex.return_value = "11"
        self.redis_client.rpop.return_value = "11"
        mock_get_by_id.return_value = MagicMock(id=11, knowledge_base_id=1)
        mock_get_kb.return_value = MagicMock()

        response = self.client.post("/document-jobs/dead-letter/replay")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"document_id": 11, "status": "replayed"},
        )
        mock_retry.assert_called_once()
        self.redis_client.lindex.assert_called_once()
        self.redis_client.rpop.assert_called_once()
        # 入主队列一次（不再把 id 写回死信）
        self.redis_client.lpush.assert_called_once()

    def test_replay_empty_returns_404(self):
        self.redis_client.lindex.return_value = None

        response = self.client.post("/document-jobs/dead-letter/replay")

        self.assertEqual(response.status_code, 404)
        self.assertIn("死信", response.json()["detail"])
        self.redis_client.rpop.assert_not_called()

    @patch("app.api.document_jobs.get_knowledge_base_for_user")
    @patch("app.api.document_jobs.retry_document")
    @patch("app.api.document_jobs.get_document_by_id")
    def test_replay_by_id_removes_and_enqueues(
        self,
        mock_get_by_id: MagicMock,
        mock_retry: MagicMock,
        mock_get_kb: MagicMock,
    ):
        mock_get_by_id.return_value = MagicMock(id=7, knowledge_base_id=1)
        mock_get_kb.return_value = MagicMock()
        self.redis_client.lrem.return_value = 1

        response = self.client.post("/document-jobs/dead-letter/7/replay")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"document_id": 7, "status": "replayed"},
        )
        mock_retry.assert_called_once()
        self.redis_client.lrem.assert_called_once()
        self.redis_client.lpush.assert_called_once()

    @patch("app.api.document_jobs.get_knowledge_base_for_user")
    @patch("app.api.document_jobs.get_document_by_id")
    def test_replay_by_id_not_in_dead_returns_404(
        self,
        mock_get_by_id: MagicMock,
        mock_get_kb: MagicMock,
    ):
        mock_get_by_id.return_value = MagicMock(id=7, knowledge_base_id=1)
        mock_get_kb.return_value = MagicMock()
        self.redis_client.lrem.return_value = 0

        response = self.client.post("/document-jobs/dead-letter/7/replay")

        self.assertEqual(response.status_code, 404)
        self.assertIn("死信中不存在", response.json()["detail"])


    @patch("app.api.document_jobs.get_document_by_id", return_value=None)
    def test_replay_missing_document_does_not_pop(
        self,
        _mock_get_by_id: MagicMock,
    ):
        self.redis_client.lindex.return_value = "99"

        response = self.client.post("/document-jobs/dead-letter/replay")

        self.assertEqual(response.status_code, 404)
        self.assertIn("文档不存在", response.json()["detail"])
        # 幽灵队头不弹出、不塞回，避免旋转共享队列
        self.redis_client.rpop.assert_not_called()
        self.redis_client.lpush.assert_not_called()

    @patch("app.api.document_jobs.get_knowledge_base_for_user", return_value=None)
    @patch("app.api.document_jobs.get_document_by_id")
    def test_replay_other_users_head_does_not_pop(
        self,
        mock_get_by_id: MagicMock,
        _mock_get_kb: MagicMock,
    ):
        self.redis_client.lindex.return_value = "11"
        mock_get_by_id.return_value = MagicMock(id=11, knowledge_base_id=1)

        response = self.client.post("/document-jobs/dead-letter/replay")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "文档不存在")
        self.redis_client.rpop.assert_not_called()
        self.redis_client.lpush.assert_not_called()

    @patch("app.api.document_jobs.get_knowledge_base_for_user")
    @patch("app.api.document_jobs.get_document_by_id")
    def test_replay_head_changed_returns_409(
        self,
        mock_get_by_id: MagicMock,
        mock_get_kb: MagicMock,
    ):
        self.redis_client.lindex.return_value = "11"
        self.redis_client.rpop.return_value = "12"
        mock_get_by_id.return_value = MagicMock(id=11, knowledge_base_id=1)
        mock_get_kb.return_value = MagicMock()

        response = self.client.post("/document-jobs/dead-letter/replay")

        self.assertEqual(response.status_code, 409)
        self.assertIn("队头已变化", response.json()["detail"])
        self.redis_client.lpush.assert_called_once()
        self.assertEqual(self.redis_client.lpush.call_args.args[1], "12")

    @patch("app.api.document_jobs.get_knowledge_base_for_user")
    @patch(
        "app.api.document_jobs.retry_document",
        side_effect=ValueError("当前状态不允许重试"),
    )
    @patch("app.api.document_jobs.get_document_by_id")
    def test_replay_invalid_status_returns_to_dead(
        self,
        mock_get_by_id: MagicMock,
        _mock_retry: MagicMock,
        mock_get_kb: MagicMock,
    ):
        self.redis_client.lindex.return_value = "11"
        self.redis_client.rpop.return_value = "11"
        mock_get_by_id.return_value = MagicMock(id=11, knowledge_base_id=1)
        mock_get_kb.return_value = MagicMock()

        response = self.client.post("/document-jobs/dead-letter/replay")

        self.assertEqual(response.status_code, 400)
        self.redis_client.lpush.assert_called_once()
        self.assertEqual(self.redis_client.lpush.call_args.args[1], "11")

    @patch("app.api.document_jobs.get_document_by_id", return_value=None)
    def test_remove_missing_document_returns_404_without_delete(
        self,
        _mock_get_by_id: MagicMock,
    ):
        self.redis_client.lrem.return_value = 1

        response = self.client.delete("/document-jobs/dead-letter/99")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "文档不存在")
        self.redis_client.lrem.assert_not_called()

    @patch("app.api.document_jobs.get_knowledge_base_for_user")
    @patch("app.api.document_jobs.get_document_by_id")
    def test_remove_existing_document_rejected(
        self,
        mock_get_by_id: MagicMock,
        mock_get_kb: MagicMock,
    ):
        mock_get_by_id.return_value = MagicMock(id=11, knowledge_base_id=1)
        mock_get_kb.return_value = MagicMock()

        response = self.client.delete("/document-jobs/dead-letter/11")

        self.assertEqual(response.status_code, 400)
        self.redis_client.lrem.assert_not_called()

    @patch("app.api.document_jobs.get_knowledge_base_for_user", return_value=None)
    @patch("app.api.document_jobs.get_document_by_id")
    def test_remove_other_users_document_returns_404(
        self,
        mock_get_by_id: MagicMock,
        _mock_get_kb: MagicMock,
    ):
        mock_get_by_id.return_value = MagicMock(id=11, knowledge_base_id=1)

        response = self.client.delete("/document-jobs/dead-letter/11")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "文档不存在")
        self.redis_client.lrem.assert_not_called()

    def test_purge_missing_does_not_remove_shared_ghosts(self):
        self.redis_client.lrange.return_value = ["9", "8"]
        self.redis_client.lrem.return_value = 1

        response = self.client.post(
            "/document-jobs/dead-letter/purge-missing?limit=50"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"purged": [], "purged_count": 0},
        )
        self.redis_client.lrem.assert_not_called()

    @patch("app.api.document_jobs.get_knowledge_base_for_user")
    @patch("app.api.document_jobs.list_documents_by_ids")
    def test_dead_letter_stats_with_items(
        self,
        mock_list_docs: MagicMock,
        mock_get_kb: MagicMock,
    ):
        self.redis_client.llen.return_value = 2
        self.redis_client.lrange.return_value = ["9", "8"]
        # 注意：MagicMock(name=...) 的 name 是 mock 自带参数，不会变成属性
        found = MagicMock()
        found.id = 9
        found.knowledge_base_id = 1
        found.name = "a.pdf"
        found.status = "failed"
        found.error_message = "boom"
        mock_list_docs.return_value = [found]
        mock_get_kb.return_value = MagicMock()

        response = self.client.get("/document-jobs/dead-letter")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["count"], 1)
        self.assertEqual(body["document_ids"], [9])
        self.assertEqual(
            body["items"],
            [
                {
                    "document_id": 9,
                    "knowledge_base_id": 1,
                    "name": "a.pdf",
                    "status": "failed",
                    "error_message": "boom",
                    "missing": False,
                },
            ],
        )
        ghost_ids = [item["document_id"] for item in body["items"]]
        self.assertNotIn(8, ghost_ids)
        self.assertNotIn(8, body["document_ids"])

    @patch("app.api.document_jobs.get_knowledge_base_for_user")
    @patch("app.api.document_jobs.list_documents_by_ids")
    def test_job_stats(
        self,
        mock_list_docs: MagicMock,
        mock_get_kb: MagicMock,
    ):
        def lrange_by_key(key, start, end):
            if key == "document:jobs:dead":
                return ["21", "22"]
            if key == "document:jobs":
                return ["11", "12"]
            return []

        self.redis_client.lrange.side_effect = lrange_by_key
        self.redis_client.scan.return_value = (
            0,
            ["document:worker:heartbeat:test"],
        )

        def docs_for_ids(_db, document_ids):
            found = {
                11: MagicMock(id=11, knowledge_base_id=1),
                12: MagicMock(id=12, knowledge_base_id=2),
                21: MagicMock(id=21, knowledge_base_id=1),
            }
            return [found[doc_id] for doc_id in document_ids if doc_id in found]

        mock_list_docs.side_effect = docs_for_ids
        mock_get_kb.side_effect = (
            lambda _db, knowledge_base_id, _user_id: (
                MagicMock() if knowledge_base_id == 1 else None
            )
        )

        response = self.client.get("/document-jobs/stats")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "pending": 1,
                "dead": 1,
                "worker": "ok",
                "worker_count": 1,
                "worker_ids": ["test"],
            },
        )
        self.redis_client.lrange.assert_any_call("document:jobs", 0, -1)
        self.redis_client.lrange.assert_any_call("document:jobs:dead", 0, -1)

    def test_job_stats_worker_stale(self):
        self.redis_client.lrange.return_value = []
        self.redis_client.scan.return_value = (0, [])

        response = self.client.get("/document-jobs/stats")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "pending": 0,
                "dead": 0,
                "worker": "stale",
                "worker_count": 0,
                "worker_ids": [],
            },
        )

    @patch("app.api.document_jobs.get_knowledge_base_for_user")
    @patch("app.api.document_jobs.enqueue_document_job", side_effect=RuntimeError("redis down"))
    @patch("app.api.document_jobs.retry_document")
    @patch("app.api.document_jobs.get_document_by_id")
    def test_replay_enqueue_failure_returns_to_dead(
        self,
        mock_get_by_id: MagicMock,
        mock_retry: MagicMock,
        _mock_enqueue: MagicMock,
        mock_get_kb: MagicMock,
    ):
        self.redis_client.lindex.return_value = "11"
        self.redis_client.rpop.return_value = "11"
        mock_get_by_id.return_value = MagicMock(id=11, knowledge_base_id=1)
        mock_get_kb.return_value = MagicMock()

        response = self.client.post("/document-jobs/dead-letter/replay")

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()["detail"], "死信重放入队失败，请稍后再试")
        mock_retry.assert_called_once()
        self.redis_client.lpush.assert_called_once()
        self.assertEqual(self.redis_client.lpush.call_args.args[1], "11")

    @patch("app.api.document_jobs.get_knowledge_base_for_user")
    @patch("app.api.document_jobs.enqueue_document_job", side_effect=RuntimeError("redis down"))
    @patch("app.api.document_jobs.retry_document")
    @patch("app.api.document_jobs.get_document_by_id")
    def test_replay_by_id_enqueue_failure_returns_to_dead(
        self,
        mock_get_by_id: MagicMock,
        mock_retry: MagicMock,
        _mock_enqueue: MagicMock,
        mock_get_kb: MagicMock,
    ):
        mock_get_by_id.return_value = MagicMock(id=7, knowledge_base_id=1)
        mock_get_kb.return_value = MagicMock()
        self.redis_client.lrem.return_value = 1

        response = self.client.post("/document-jobs/dead-letter/7/replay")

        self.assertEqual(response.status_code, 500)
        mock_retry.assert_called_once()
        self.redis_client.lpush.assert_called_once()
        self.assertEqual(self.redis_client.lpush.call_args.args[1], "7")

