import logging

from redis import Redis

from app.core.config import settings

logger = logging.getLogger("app.job_queue")


def enqueue_document_job(redis_client: Redis, document_id: int) -> None:
    """上传后入队；LPUSH +（B）RPOP 组成 FIFO 队列。"""
    key = settings.DOCUMENT_JOB_QUEUE_KEY
    redis_client.lpush(key, str(document_id))
    logger.info("document_job_enqueued document_id=%s", document_id)


def dequeue_document_job(redis_client: Redis) -> int | None:
    """非阻塞弹出一个任务；空队列返回 None。"""
    key = settings.DOCUMENT_JOB_QUEUE_KEY
    raw = redis_client.rpop(key)
    if raw is None:
        return None
    return int(raw)


def blocking_dequeue_document_job(
    redis_client: Redis,
    timeout_seconds: int = 5,
) -> int | None:
    """
    阻塞弹出一个任务（BRPOP）。

    必须与 LPUSH 配对用 BRPOP（从右侧取），才能保持 FIFO。
    timeout 内无任务返回 None，便于 worker 响应停止信号。
    """
    key = settings.DOCUMENT_JOB_QUEUE_KEY
    item = redis_client.brpop(key, timeout=timeout_seconds)
    if item is None:
        return None
    _, raw = item
    return int(raw)


def enqueue_document_dead_letter(redis_client: Redis, document_id: int) -> None:
    """消费失败时写入死信队列，便于排查与人工重试。"""
    key = settings.DOCUMENT_JOB_DEAD_LETTER_KEY
    redis_client.lpush(key, str(document_id))
    logger.warning("document_job_dead_letter document_id=%s", document_id)

