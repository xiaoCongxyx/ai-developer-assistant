"""get_redis 的 socket_timeout 必须大于 worker BRPOP 等待，避免空队列误杀进程。"""

import unittest
from unittest.mock import MagicMock, patch

from app.core.redis_client import get_redis


class TestRedisClientSocketTimeout(unittest.TestCase):
    @patch("app.core.redis_client.Redis.from_url")
    def test_socket_timeout_greater_than_brpop_default(self, from_url: MagicMock):
        from_url.return_value = MagicMock()

        get_redis()

        kwargs = from_url.call_args.kwargs
        self.assertTrue(kwargs.get("decode_responses"))
        self.assertGreater(kwargs.get("socket_timeout"), 5)
        self.assertEqual(kwargs.get("socket_connect_timeout"), 5)
