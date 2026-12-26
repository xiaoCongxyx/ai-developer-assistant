import logging

from fastapi import HTTPException, status
from redis import Redis

from app.core.config import settings

logger = logging.getLogger("app.rate_limit")


def _login_fail_key(username: str) -> str:
    """
    Redis 键：登录失败次数。
    """
    return f"login:fail:{username}"

def ensure_login_not_blocked(redis_client: Redis, username: str) -> None:
    """若已超限则抛 429；带 Retry-After（秒）。Redis 异常时放行。"""
    key = _login_fail_key(username)
    try:
        # 获取登录失败次数
        raw = redis_client.get(key)
    except Exception:
        logger.exception("rate_limit_check_failed username=%s", username)
        return

    # 如果登录失败次数超过限制，则抛出 429 错误
    if raw is not None and int(raw) >= settings.LOGIN_FAIL_LIMIT:
        try:
            ttl = int(redis_client.ttl(key) or 0)
        except Exception:
            ttl = 0
        retry_after = ttl if ttl > 0 else settings.LOGIN_FAIL_WINDOW_SECONDS
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="登录尝试过多，请稍后再试",
            headers={"Retry-After": str(retry_after)},
        )

def record_login_failure(redis_client: Redis, username: str) -> None:
    """失败一次：INCR，并在窗口首次失败时设置 TTL。"""
    key = _login_fail_key(username)

    try:
        # 增加登录失败次数
        count = redis_client.incr(key) 
        if count == 1:
            # 在窗口首次失败时设置 TTL
            redis_client.expire(key, settings.LOGIN_FAIL_WINDOW_SECONDS)  
    except Exception:
        logger.exception("rate_limit_incr_failed username=%s", username)

def clear_login_failures(redis_client: Redis, username: str) -> None:
    """登录成功：清掉失败计数。"""
    try:
        # 清掉失败计数
        redis_client.delete(_login_fail_key(username))
    except Exception:
        logger.exception("rate_limit_clear_failed username=%s", username)


def _chat_rate_key(user_id: int) -> str:
    """Redis 键：用户聊天请求计数（固定窗口）。"""
    return f"chat:rate:{user_id}"


def consume_chat_quota(redis_client: Redis, user_id: int) -> None:
    """
    占用一次聊天配额；超限抛 429。

    实现：INCR + 首次设置 TTL（固定窗口）。
    Redis 异常时放行，避免限流把主链路打挂（和登录限流同一取舍）。
    面试点：限流是保护，不是强一致业务；依赖故障时选择降级放行。
    """
    key = _chat_rate_key(user_id)
    try:
        count = redis_client.incr(key)
        if count == 1:
            redis_client.expire(key, settings.CHAT_RATE_WINDOW_SECONDS)
        if count > settings.CHAT_RATE_LIMIT:
            # Retry-After：告诉客户端多久后再试（秒）
            try:
                ttl = int(redis_client.ttl(key) or 0)
            except Exception:
                ttl = 0
            retry_after = ttl if ttl > 0 else settings.CHAT_RATE_WINDOW_SECONDS
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="请求过于频繁，请稍后再试",
                headers={"Retry-After": str(retry_after)},
            )
    except HTTPException:
        raise
    except Exception:
        logger.exception("chat_rate_limit_failed user_id=%s", user_id)