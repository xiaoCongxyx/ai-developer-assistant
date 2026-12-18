import unittest
from unittest.mock import MagicMock

from app.core.job_queue import (
    blocking_dequeue_document_job,
    dequeue_document_job,
    enqueue_document_dead_letter,
    enqueue_document_job,
)


class TestDocumentJobQueue(unittest.TestCase):
    def test_enqueue_lpush_string_id(self):
        redis_client = MagicMock()
        enqueue_document_job(redis_client, 42)
        redis_client.lpush.assert_called_once()
        args = redis_client.lpush.call_args.args
        self.assertEqual(args[1], "42")

    def test_dequeue_empty_returns_none(self):
        redis_client = MagicMock()
        redis_client.rpop.return_value = None
        self.assertIsNone(dequeue_document_job(redis_client))

    def test_dequeue_returns_int(self):
        redis_client = MagicMock()
        redis_client.rpop.return_value = "7"
        self.assertEqual(dequeue_document_job(redis_client), 7)

    def test_blocking_dequeue_uses_brpop(self):
        redis_client = MagicMock()
        redis_client.brpop.return_value = ("document:jobs", "9")
        self.assertEqual(blocking_dequeue_document_job(redis_client, 5), 9)
        redis_client.brpop.assert_called_once()

    def test_blocking_dequeue_timeout_returns_none(self):
        redis_client = MagicMock()
        redis_client.brpop.return_value = None
        self.assertIsNone(blocking_dequeue_document_job(redis_client, 5))

    def test_enqueue_dead_letter(self):
        redis_client = MagicMock()
        enqueue_document_dead_letter(redis_client, 3)
        redis_client.lpush.assert_called_once()
        self.assertEqual(redis_client.lpush.call_args.args[1], "3")

