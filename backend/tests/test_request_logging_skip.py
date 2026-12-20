"""访问日志跳过探针路径，避免 Docker healthcheck 刷屏。"""

import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import settings
from app.middleware.request_logging import RequestLoggingMiddleware


class TestRequestLoggingSkip(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.add_middleware(RequestLoggingMiddleware)

        @self.app.get("/health")
        def health():
            return {"ok": True}

        @self.app.get("/chat")
        def chat():
            return {"ok": True}

        self.client = TestClient(self.app)

    @patch("app.middleware.request_logging.logger.info")
    def test_health_skips_access_log(self, mock_info):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        # 探针路径：有响应、有 Request ID，但不写 access 行
        self.assertTrue(response.headers.get("x-request-id"))
        mock_info.assert_not_called()

    @patch("app.middleware.request_logging.logger.info")
    def test_business_path_writes_access_log(self, mock_info):
        response = self.client.get("/chat")
        self.assertEqual(response.status_code, 200)
        mock_info.assert_called_once()

    @patch("app.middleware.request_logging.logger.warning")
    @patch("app.middleware.request_logging.logger.info")
    @patch("app.middleware.request_logging.time.perf_counter")
    def test_slow_request_uses_warning(self, mock_perf, mock_info, mock_warning):
        # TestClient 路径里 perf_counter 可能在 middleware 前后被多调；
        # 用单调递增时钟，任意两次相减都 ≥ 慢请求阈值。
        step_s = (settings.ACCESS_LOG_SLOW_REQUEST_MS + 100) / 1000.0
        calls = {"n": 0}

        def fake_perf() -> float:
            calls["n"] += 1
            return calls["n"] * step_s

        mock_perf.side_effect = fake_perf

        response = self.client.get("/chat")
        self.assertEqual(response.status_code, 200)
        mock_warning.assert_called_once()
        mock_info.assert_not_called()
