import logging
import socket

from redis import Redis
from redis.exceptions import TimeoutError as RedisTimeoutError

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

    读超时（socket_timeout 与 BRPOP 竞态、网络抖动）也视为空轮询，
    避免 worker 进程因未捕获异常退出。ConnectionError 仍上抛，
    让进程重启比假装空转更安全。
    """
    key = settings.DOCUMENT_JOB_QUEUE_KEY
    try:
        item = redis_client.brpop(key, timeout=timeout_seconds)
    except RedisTimeoutError:
        logger.warning(
            "document_job_brpop_socket_timeout timeout_seconds=%s",
            timeout_seconds,
        )
        return None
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


def peek_document_dead_letter(redis_client: Redis) -> int | None:
    """
    只读查看死信队头，不弹出。

    与 RPOP 一样看右侧：LINDEX -1。空队列返回 None。
    FIFO 重放要先确认队头属于当前用户，确认前不能 RPOP。
    """
    key = settings.DOCUMENT_JOB_DEAD_LETTER_KEY
    raw = redis_client.lindex(key, -1)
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


def list_document_dead_letter_ids(
    redis_client: Redis,
    limit: int = 50,
) -> list[int]:
    """
    只读列出死信中的 document_id（不弹出）。

    LRANGE 0..limit-1；与 LPUSH 配合时，下标 0 是较新进入死信的。
    """
    if limit <= 0:
        return []
    key = settings.DOCUMENT_JOB_DEAD_LETTER_KEY
    raw_list = redis_client.lrange(key, 0, limit - 1) or []
    return [int(raw) for raw in raw_list]


def remove_document_dead_letter(redis_client: Redis, document_id: int) -> int:
    """
    从死信 List 删除指定 document_id（LREM count=0 删全部匹配）。

    返回实际删除条数。用于清理幽灵 id，不是业务重试。
    """
    key = settings.DOCUMENT_JOB_DEAD_LETTER_KEY
    removed = redis_client.lrem(key, 0, str(document_id))
    logger.info(
        "document_job_dead_letter_removed document_id=%s removed=%s",
        document_id,
        removed,
    )
    return int(removed or 0)


def count_document_job(redis_client: Redis) -> int:
    """
    返回主队列当前长度（待 worker 消费的积压）。

    与死信 count 对称：都用 LLEN，只读、O(1)。
    """
    key = settings.DOCUMENT_JOB_QUEUE_KEY
    return int(redis_client.llen(key) or 0)


def list_document_job_ids(redis_client: Redis) -> list[int]:
    """
    只读列出主队列中的 document_id（不弹出）。

    LRANGE 0 -1 读出全部元素。统计接口要按用户过滤，不能只用 LLEN。
    """
    key = settings.DOCUMENT_JOB_QUEUE_KEY
    raw_list = redis_client.lrange(key, 0, -1) or []
    return [int(raw) for raw in raw_list]


def list_all_document_dead_letter_ids(redis_client: Redis) -> list[int]:
    """只读列出全部死信 document_id，供按用户统计使用。"""
    key = settings.DOCUMENT_JOB_DEAD_LETTER_KEY
    raw_list = redis_client.lrange(key, 0, -1) or []
    return [int(raw) for raw in raw_list]


def get_document_worker_id() -> str:
    """
    实例 ID：默认主机名（Compose 里通常是容器 ID 前缀）。
    也可用环境变量 DOCUMENT_WORKER_ID 覆盖，便于本机多进程调试。
    """
    return settings.DOCUMENT_WORKER_ID or socket.gethostname()


def _worker_heartbeat_key(worker_id: str) -> str:
    return f"{settings.DOCUMENT_WORKER_HEARTBEAT_KEY}:{worker_id}"


def touch_document_worker_heartbeat(
    redis_client: Redis,
    worker_id: str | None = None,
) -> None:
    """本实例刷新自己的心跳 key（SET + EX）。"""
    wid = worker_id or get_document_worker_id()
    key = _worker_heartbeat_key(wid)
    ttl = settings.DOCUMENT_WORKER_HEARTBEAT_TTL_SECONDS
    redis_client.set(key, "1", ex=ttl)


def document_worker_heartbeat_alive_self(
    redis_client: Redis,
    worker_id: str | None = None,
) -> bool:
    """本实例心跳是否仍在（给容器 healthcheck 用）。"""
    wid = worker_id or get_document_worker_id()
    return bool(redis_client.get(_worker_heartbeat_key(wid)))


def list_document_worker_ids(redis_client: Redis) -> list[str]:
    """
    当前仍有心跳的 worker 实例 ID 列表。

    key 形如 document:worker:heartbeat:{id}，取前缀后的后缀。
    解决什么：排障时对照 compose / 日志里的 worker_id。
    """
    prefix = f"{settings.DOCUMENT_WORKER_HEARTBEAT_KEY}:"
    pattern = f"{prefix}*"
    ids: list[str] = []
    cursor = 0
    while True:
        cursor, keys = redis_client.scan(cursor=cursor, match=pattern, count=50)
        for raw in keys:
            key = raw.decode() if isinstance(raw, bytes) else str(raw)
            if key.startswith(prefix):
                ids.append(key[len(prefix) :])
        if cursor == 0:
            return sorted(ids)


def count_document_worker_heartbeats(redis_client: Redis) -> int:
    """当前仍有心跳的 worker 实例数（与 list 同源）。"""
    return len(list_document_worker_ids(redis_client))


def document_worker_heartbeat_alive(redis_client: Redis) -> bool:
    """是否至少有一个 worker 近期有心跳（给 /ready、stats 用）。"""
    return count_document_worker_heartbeats(redis_client) > 0

