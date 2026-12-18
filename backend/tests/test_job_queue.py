import unittest
from unittest.mock import MagicMock

from app.core.job_queue import (
    blocking_dequeue_document_job,
    count_document_dead_letter,
    count_document_job,
    dequeue_document_dead_letter,
    dequeue_document_job,
    document_worker_heartbeat_alive,
    enqueue_document_dead_letter,
    enqueue_document_job,
    replay_document_dead_letter,
    touch_document_worker_heartbeat,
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

    def test_dequeue_dead_letter_empty_returns_none(self):
        redis_client = MagicMock()
        redis_client.rpop.return_value = None
        self.assertIsNone(dequeue_document_dead_letter(redis_client))

    def test_replay_dead_letter_moves_to_main_queue(self):
        redis_client = MagicMock()
        # 第一次 rpop：从死信取出；之后主队列 enqueue 用 lpush
        redis_client.rpop.return_value = "7"

        replayed = replay_document_dead_letter(redis_client)

        self.assertEqual(replayed, 7)
        redis_client.rpop.assert_called_once()
        redis_client.lpush.assert_called_once()
        self.assertEqual(redis_client.lpush.call_args.args[1], "7")

    def test_replay_dead_letter_empty_returns_none(self):
        redis_client = MagicMock()
        redis_client.rpop.return_value = None
        self.assertIsNone(replay_document_dead_letter(redis_client))
        redis_client.lpush.assert_not_called()

    def test_count_dead_letter(self):
        redis_client = MagicMock()
        redis_client.llen.return_value = 4
        self.assertEqual(count_document_dead_letter(redis_client), 4)

    def test_count_document_job(self):
        redis_client = MagicMock()
        redis_client.llen.return_value = 5
        self.assertEqual(count_document_job(redis_client), 5)

    def test_touch_worker_heartbeat_sets_ttl(self):
        redis_client = MagicMock()
        touch_document_worker_heartbeat(redis_client)
        redis_client.set.assert_called_once()
        kwargs = redis_client.set.call_args.kwargs
        self.assertIn("ex", kwargs)
        self.assertEqual(redis_client.set.call_args.args[1], "1")

    def test_worker_heartbeat_alive(self):
        redis_client = MagicMock()
        redis_client.get.return_value = "1"
        self.assertTrue(document_worker_heartbeat_alive(redis_client))
        redis_client.get.return_value = None
        self.assertFalse(document_worker_heartbeat_alive(redis_client))

