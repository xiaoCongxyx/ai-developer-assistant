from redis import Redis

from app.core.config import settings

def get_redis() -> Redis:
    """
    按配置创建 Redis 客户端。

    decode_responses=True 让 get 直接返回 str，业务更好写。

    socket_timeout 必须严格大于 worker 的 BRPOP 等待（当前 5s）。
    redis-py 8.x 默认 socket_timeout=5，与 BRPOP=5 竞态会抛
    TimeoutError，导致 document-worker 崩溃重启。
    """
    return Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        # 读超时 > BRPOP 阻塞秒数，给服务端返回 nil 留余量
        socket_timeout=15,
        socket_connect_timeout=5,
    )
