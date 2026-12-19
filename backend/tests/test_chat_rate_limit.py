import unittest
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app.core.rate_limit import consume_chat_quota


class TestChatRateLimit(unittest.TestCase):
    def test_allows_when_under_limit(self):
        redis_client = MagicMock()
        redis_client.incr.return_value = 1
        consume_chat_quota(redis_client, user_id=42)
        redis_client.expire.assert_called_once()

    def test_blocks_when_over_limit(self):
        redis_client = MagicMock()
        # 默认 CHAT_RATE_LIMIT=30；第 31 次应 429
        redis_client.incr.return_value = 31
        redis_client.ttl.return_value = 10

        with self.assertRaises(HTTPException) as ctx:
            consume_chat_quota(redis_client, user_id=42)

        self.assertEqual(ctx.exception.status_code, 429)

    def test_429_includes_retry_after(self):
        redis_client = MagicMock()
        redis_client.incr.return_value = 31
        redis_client.ttl.return_value = 42

        with self.assertRaises(HTTPException) as ctx:
            consume_chat_quota(redis_client, user_id=42)

        self.assertEqual(ctx.exception.status_code, 429)
        self.assertEqual(ctx.exception.headers.get("Retry-After"), "42")

    def test_skips_expire_after_first(self):
        redis_client = MagicMock()
        redis_client.incr.return_value = 2
        consume_chat_quota(redis_client, user_id=42)
        redis_client.expire.assert_not_called()

    def test_redis_failure_fails_open(self):
        redis_client = MagicMock()
        redis_client.incr.side_effect = ConnectionError("redis down")
        # 不抛异常：限流降级放行
        consume_chat_quota(redis_client, user_id=42)

    def test_uses_configured_limit(self):
        redis_client = MagicMock()
        redis_client.incr.return_value = 3
        redis_client.ttl.return_value = 5
        with patch("app.core.rate_limit.settings") as mock_settings:
            mock_settings.CHAT_RATE_LIMIT = 2
            mock_settings.CHAT_RATE_WINDOW_SECONDS = 60
            with self.assertRaises(HTTPException) as ctx:
                consume_chat_quota(redis_client, user_id=7)
            self.assertEqual(ctx.exception.status_code, 429)
            self.assertEqual(ctx.exception.headers.get("Retry-After"), "5")
