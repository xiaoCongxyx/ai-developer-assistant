import unittest
from unittest.mock import MagicMock

from fastapi import HTTPException

from app.core.rate_limit import (
    clear_login_failures,
    ensure_login_not_blocked,
    record_login_failure,
)


class TestLoginRateLimit(unittest.TestCase):
    def test_blocked_when_count_reaches_limit(self):
        redis_client = MagicMock()
        redis_client.get.return_value = "5"  # 默认 LOGIN_FAIL_LIMIT=5
        redis_client.ttl.return_value = 37

        with self.assertRaises(HTTPException) as ctx:
            ensure_login_not_blocked(redis_client, "alice")

        self.assertEqual(ctx.exception.status_code, 429)
        self.assertEqual(ctx.exception.headers.get("Retry-After"), "37")

    def test_not_blocked_when_under_limit(self):
        redis_client = MagicMock()
        redis_client.get.return_value = "4"
        ensure_login_not_blocked(redis_client, "alice")  # 不抛异常即可

    def test_record_failure_sets_ttl_on_first_incr(self):
        redis_client = MagicMock()
        redis_client.incr.return_value = 1
        record_login_failure(redis_client, "alice")
        redis_client.expire.assert_called_once()

    def test_record_failure_skips_expire_after_first(self):
        redis_client = MagicMock()
        redis_client.incr.return_value = 2
        record_login_failure(redis_client, "alice")
        redis_client.expire.assert_not_called()

    def test_clear_deletes_key(self):
        redis_client = MagicMock()
        clear_login_failures(redis_client, "alice")
        redis_client.delete.assert_called_once()
