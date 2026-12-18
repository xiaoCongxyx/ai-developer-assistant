"""死信重放 HTTP 接口：用依赖覆盖，不连真实 Redis/DB。"""

import unittest
from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_redis_client
from app.api.document_jobs import router as document_jobs_router
from app.models.user import User


class TestDocumentJobsReplayApi(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(document_jobs_router)
        self.redis_client = MagicMock()
        fake_user = MagicMock(spec=User)

        self.app.dependency_overrides[get_redis_client] = lambda: self.redis_client
        self.app.dependency_overrides[get_current_user] = lambda: fake_user
        self.client = TestClient(self.app)

    def tearDown(self):
        self.app.dependency_overrides.clear()

    def test_replay_returns_document_id(self):
        self.redis_client.rpop.return_value = "11"

        response = self.client.post("/document-jobs/dead-letter/replay")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"document_id": 11, "status": "replayed"},
        )
        self.redis_client.lpush.assert_called_once()

    def test_replay_empty_returns_404(self):
        self.redis_client.rpop.return_value = None

        response = self.client.post("/document-jobs/dead-letter/replay")

        self.assertEqual(response.status_code, 404)
        self.assertIn("死信", response.json()["detail"])

    def test_dead_letter_stats(self):
        self.redis_client.llen.return_value = 2

        response = self.client.get("/document-jobs/dead-letter")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"count": 2})

    def test_job_stats(self):
        # llen 会被调两次（pending + dead）；用 side_effect 区分
        self.redis_client.llen.side_effect = [3, 1]
        self.redis_client.scan.return_value = (
            0,
            ["document:worker:heartbeat:test"],
        )

        response = self.client.get("/document-jobs/stats")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "pending": 3,
                "dead": 1,
                "worker": "ok",
                "worker_count": 1,
                "worker_ids": ["test"],
            },
        )

    def test_job_stats_worker_stale(self):
        self.redis_client.llen.side_effect = [0, 0]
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
