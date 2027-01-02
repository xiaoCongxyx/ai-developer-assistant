import unittest
from unittest.mock import MagicMock, patch

from app.core.job_queue import (
    blocking_dequeue_document_job,
    count_document_dead_letter,
    count_document_job,
    dequeue_document_dead_letter,
    dequeue_document_job,
    count_document_worker_heartbeats,
    document_worker_heartbeat_alive,
    document_worker_heartbeat_alive_self,
    enqueue_document_dead_letter,
    enqueue_document_job,
    list_all_document_dead_letter_ids,
    list_document_dead_letter_ids,
    list_document_job_ids,
    list_document_worker_ids,
    peek_document_dead_letter,
    remove_document_dead_letter,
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

    def test_blocking_dequeue_redis_timeout_returns_none(self):
        from redis.exceptions import TimeoutError as RedisTimeoutError

        redis_client = MagicMock()
        redis_client.brpop.side_effect = RedisTimeoutError(
            "Timeout reading from socket"
        )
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

    def test_peek_dead_letter_uses_lindex_minus_one(self):
        redis_client = MagicMock()
        redis_client.lindex.return_value = "11"
        self.assertEqual(peek_document_dead_letter(redis_client), 11)
        redis_client.lindex.assert_called_once()
        self.assertEqual(redis_client.lindex.call_args.args[1], -1)
        redis_client.rpop.assert_not_called()

    def test_peek_dead_letter_empty_returns_none(self):
        redis_client = MagicMock()
        redis_client.lindex.return_value = None
        self.assertIsNone(peek_document_dead_letter(redis_client))
        redis_client.lindex.assert_called_once()
        self.assertEqual(redis_client.lindex.call_args.args[1], -1)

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

    def test_list_dead_letter_ids(self):
        redis_client = MagicMock()
        redis_client.lrange.return_value = ["9", "8"]
        self.assertEqual(
            list_document_dead_letter_ids(redis_client, limit=50),
            [9, 8],
        )
        redis_client.lrange.assert_called_once_with(
            redis_client.lrange.call_args.args[0],
            0,
            49,
        )

    def test_remove_dead_letter(self):
        redis_client = MagicMock()
        redis_client.lrem.return_value = 2
        self.assertEqual(remove_document_dead_letter(redis_client, 9), 2)
        redis_client.lrem.assert_called_once()
        self.assertEqual(redis_client.lrem.call_args.args[1], 0)
        self.assertEqual(redis_client.lrem.call_args.args[2], "9")

    def test_count_document_job(self):
        redis_client = MagicMock()
        redis_client.llen.return_value = 5
        self.assertEqual(count_document_job(redis_client), 5)

    def test_list_document_job_ids_uses_full_lrange(self):
        redis_client = MagicMock()
        redis_client.lrange.return_value = ["11", "12"]
        self.assertEqual(list_document_job_ids(redis_client), [11, 12])
        redis_client.lrange.assert_called_once_with(
            redis_client.lrange.call_args.args[0],
            0,
            -1,
        )

    def test_list_all_document_dead_letter_ids_uses_full_lrange(self):
        redis_client = MagicMock()
        redis_client.lrange.return_value = ["21", "22"]
        self.assertEqual(list_all_document_dead_letter_ids(redis_client), [21, 22])
        redis_client.lrange.assert_called_once_with(
            redis_client.lrange.call_args.args[0],
            0,
            -1,
        )

    def test_touch_worker_heartbeat_sets_ttl(self):
        redis_client = MagicMock()
        with patch(
            "app.core.job_queue.get_document_worker_id",
            return_value="test-worker",
        ):
            touch_document_worker_heartbeat(redis_client)
        redis_client.set.assert_called_once()
        args = redis_client.set.call_args.args
        self.assertTrue(args[0].endswith(":test-worker"))
        self.assertEqual(args[1], "1")
        self.assertIn("ex", redis_client.set.call_args.kwargs)

    def test_worker_heartbeat_alive_self(self):
        redis_client = MagicMock()
        redis_client.get.return_value = "1"
        with patch(
            "app.core.job_queue.get_document_worker_id",
            return_value="test-worker",
        ):
            self.assertTrue(document_worker_heartbeat_alive_self(redis_client))
        redis_client.get.return_value = None
        with patch(
            "app.core.job_queue.get_document_worker_id",
            return_value="test-worker",
        ):
            self.assertFalse(document_worker_heartbeat_alive_self(redis_client))

    def test_list_worker_ids_sorted(self):
        redis_client = MagicMock()
        redis_client.scan.return_value = (
            0,
            [
                "document:worker:heartbeat:b",
                "document:worker:heartbeat:a",
            ],
        )
        self.assertEqual(list_document_worker_ids(redis_client), ["a", "b"])

    def test_count_worker_heartbeats(self):
        redis_client = MagicMock()
        redis_client.scan.return_value = (
            0,
            [
                "document:worker:heartbeat:a",
                "document:worker:heartbeat:b",
            ],
        )
        self.assertEqual(count_document_worker_heartbeats(redis_client), 2)

    def test_worker_heartbeat_alive_any(self):
        redis_client = MagicMock()
        redis_client.scan.return_value = (
            0,
            ["document:worker:heartbeat:a"],
        )
        self.assertTrue(document_worker_heartbeat_alive(redis_client))
        redis_client.scan.return_value = (0, [])
        self.assertFalse(document_worker_heartbeat_alive(redis_client))

