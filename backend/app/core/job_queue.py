import logging

from redis import Redis

from app.core.config import settings

logger = logging.getLogger("app.job_queue")


def enqueue_document_job(redis_client: Redis, document_id: int) -> None:
    """上传后入队；List 左侧推进，右侧弹出（队列）。"""
    key = settings.DOCUMENT_JOB_QUEUE_KEY
    redis_client.lpush(key, str(document_id))
    logger.info("document_job_enqueued document_id=%s", document_id)


def dequeue_document_job(redis_client: Redis) -> int | None:
    """弹出一个任务；空队列返回 None。"""
    key = settings.DOCUMENT_JOB_QUEUE_KEY
    raw = redis_client.rpop(key)
    if raw is None:
        return None
    return int(raw)


async def consume_one_document_job(redis_client: Redis) -> None:
    """
    消费队列中的一个文档任务。

    本步仍由 API 的 BackgroundTasks 触发；下一步再拆独立 worker。
    redis_client 使用应用级连接，不要在这里 close。
    """
    # 延迟导入，避免 job_queue ↔ document_tasks 循环依赖。
    from app.tasks.document_tasks import process_document_task

    job_id = dequeue_document_job(redis_client)
    if job_id is None:
        logger.warning("document_job_queue_empty")
        return
    await process_document_task(job_id)
