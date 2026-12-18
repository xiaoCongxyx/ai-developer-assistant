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


def dequeue_document_dead_letter(redis_client: Redis) -> int | None:
    """
    非阻塞从死信弹出一条。

    解决什么：运维/API 要把失败任务挪回主队列前，先从 dead 取出。
    为什么 RPOP：与 LPUSH 配对，和主队列一样保持 FIFO（先失败的先重放）。
    """
    key = settings.DOCUMENT_JOB_DEAD_LETTER_KEY
    raw = redis_client.rpop(key)
    if raw is None:
        return None
    return int(raw)


def replay_document_dead_letter(redis_client: Redis) -> int | None:
    """
    从死信弹出一条并重新入主队列。

    返回重放的 document_id；死信为空则返回 None。
    边界：只搬队列，不改 DB 状态；业务侧若需 pending，用已有 retry API。
    """
    document_id = dequeue_document_dead_letter(redis_client)
    if document_id is None:
        return None
    enqueue_document_job(redis_client, document_id)
    logger.info("document_job_dead_letter_replayed document_id=%s", document_id)
    return document_id


def count_document_dead_letter(redis_client: Redis) -> int:
    """
    返回死信队列当前长度。

    解决什么：运维/前端先看积压再决定是否 replay。
    用 LLEN：O(1) 读长度，不弹出元素。
    """
    key = settings.DOCUMENT_JOB_DEAD_LETTER_KEY
    return int(redis_client.llen(key) or 0)


def count_document_job(redis_client: Redis) -> int:
    """
    返回主队列当前长度（待 worker 消费的积压）。

    与死信 count 对称：都用 LLEN，只读、O(1)。
    """
    key = settings.DOCUMENT_JOB_QUEUE_KEY
    return int(redis_client.llen(key) or 0)


def touch_document_worker_heartbeat(redis_client: Redis) -> None:
    """
    worker 存活时刷新心跳。

    SET + EX：key 在 TTL 内存在即表示近期还在跑。
    """
    key = settings.DOCUMENT_WORKER_HEARTBEAT_KEY
    ttl = settings.DOCUMENT_WORKER_HEARTBEAT_TTL_SECONDS
    redis_client.set(key, "1", ex=ttl)


def document_worker_heartbeat_alive(redis_client: Redis) -> bool:
    """心跳 key 是否仍存在（未过期）。"""
    key = settings.DOCUMENT_WORKER_HEARTBEAT_KEY
    return bool(redis_client.get(key))

