import logging

from fastapi import HTTPException, status
from redis import Redis

logger = logging.getLogger("app.rate_limit")

# 60 秒内同一用户名失败超过该次数则拒绝。
LOGIN_FAIL_LIMIT = 5
LOGIN_FAIL_WINDOW_SECONDS = 60

def _login_fail_key(username: str) -> str:
    """
    Redis 键：登录失败次数。
    """
    return f"login:fail:{username}"

def ensure_login_not_blocked(redis_client: Redis, username: str) -> None:
    """若已超限则由调用方转成 HTTP 429；Redis 异常时放行。"""
    try:
        # 获取登录失败次数
        raw = redis_client.get(_login_fail_key(username))
    except Exception:
        logger.exception("rate_limit_check_failed username=%s", username)
        return

    # 如果登录失败次数超过限制，则抛出 429 错误
    if raw is not None and int(raw) >= LOGIN_FAIL_LIMIT:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="登录尝试过多，请稍后再试",
        )

def record_login_failure(redis_client: Redis, username: str) -> None:
    """失败一次：INCR，并在窗口首次失败时设置 TTL。"""
    key = _login_fail_key(username)

    try:
        # 增加登录失败次数
        count = redis_client.incr(key) 
        if count == 1:
            # 在窗口首次失败时设置 TTL
            redis_client.expire(key, LOGIN_FAIL_WINDOW_SECONDS)  
    except Exception:
        logger.exception("rate_limit_incr_failed username=%s", username)

def clear_login_failures(redis_client: Redis, username: str) -> None:
    """登录成功：清掉失败计数。"""
    try:
        # 清掉失败计数
        redis_client.delete(_login_fail_key(username))
    except Exception:
        logger.exception("rate_limit_clear_failed username=%s", username)