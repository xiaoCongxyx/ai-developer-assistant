"""/ready 附带队列软指标：积压不参与 503 判定。"""

import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_redis_client
from app.api.health import router as health_router


class TestReadyQueueSoftMetric(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(health_router)
        self.redis = MagicMock()
        self.redis.ping.return_value = True
        # pending 然后 dead
        self.redis.llen.side_effect = [2, 1]
        # 默认至少有一个实例心跳 → worker ok（alive_any 用 SCAN）
        self.redis.scan.return_value = (
            0,
            ["document:worker:heartbeat:test"],
        )  # list_document_worker_ids → ["test"]
        self.app.dependency_overrides[get_redis_client] = lambda: self.redis
        self.client = TestClient(self.app)

    def tearDown(self):
        self.app.dependency_overrides.clear()

    @patch("app.api.health.SessionLocal")
    @patch("app.api.health.AsyncQdrantClient")
    @patch("app.api.health.AsyncOpenAI")
    def test_ready_includes_queue_without_affecting_success(
        self,
        mock_openai_cls: MagicMock,
        mock_qdrant_cls: MagicMock,
        mock_session_local: MagicMock,
    ):
        mock_session_local.return_value = MagicMock()

        qdrant = MagicMock()
        qdrant.get_collections = AsyncMock(return_value=None)
        qdrant.close = AsyncMock()
        mock_qdrant_cls.return_value = qdrant

        llm = MagicMock()
        llm.models.list = AsyncMock(return_value=None)
        llm.close = AsyncMock()
        mock_openai_cls.return_value = llm

        response = self.client.get("/ready")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["success"])
        self.assertEqual(
            body["queue"],
            {
                "pending": 2,
                "dead": 1,
                "worker": "ok",
                "worker_count": 1,
                "worker_ids": ["test"],
            },
        )
        # checks 里不应出现 queue 键（软指标与依赖探针分开）
        self.assertNotIn("queue", body["checks"])

    @patch("app.api.health.SessionLocal")
    @patch("app.api.health.AsyncQdrantClient")
    @patch("app.api.health.AsyncOpenAI")
    def test_ready_worker_stale_still_success(
        self,
        mock_openai_cls: MagicMock,
        mock_qdrant_cls: MagicMock,
        mock_session_local: MagicMock,
    ):
        mock_session_local.return_value = MagicMock()
        qdrant = MagicMock()
        qdrant.get_collections = AsyncMock(return_value=None)
        qdrant.close = AsyncMock()
        mock_qdrant_cls.return_value = qdrant
        llm = MagicMock()
        llm.models.list = AsyncMock(return_value=None)
        llm.close = AsyncMock()
        mock_openai_cls.return_value = llm

        self.redis.scan.return_value = (0, [])
        self.redis.llen.side_effect = [0, 0]

        response = self.client.get("/ready")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["success"])
        self.assertEqual(body["queue"]["worker"], "stale")
        self.assertEqual(body["queue"]["worker_count"], 0)
        self.assertEqual(body["queue"]["worker_ids"], [])
