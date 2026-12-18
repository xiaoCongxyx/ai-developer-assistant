import unittest
from unittest.mock import MagicMock

from app.core.job_queue import dequeue_document_job, enqueue_document_job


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
