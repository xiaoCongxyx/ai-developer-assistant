from redis import Redis

from app.core.config import settings

def get_redis() -> Redis:
    """
    按配置创建 Redis 客户端。

    先提供工厂函数；连接池/生命周期后续再收紧。
    decode_responses=True 让 get 直接返回 str，业务更好写。
    """
    return Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
    )