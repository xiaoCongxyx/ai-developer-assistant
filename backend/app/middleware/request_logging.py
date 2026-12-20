import json
import logging
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger("app.access")

# 超过该耗时的请求打 warning，便于按级别筛慢接口（可后续再做成配置）
SLOW_REQUEST_MS = 3000.0


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """为每个请求分配 Request ID，并记录方法/路径/状态码/耗时（一行 JSON）。"""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        # 客户端可传入；没有则服务端生成。便于前后端用同一 ID 对日志。
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id

        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000

        response.headers["X-Request-ID"] = request_id

        # 探针/轮询不写 access log，避免淹没业务请求（Docker 每 10s 探 /health）
        if request.url.path in ("/health", "/ready"):
            return response

        # 结构化访问日志：固定字段，便于检索与后续接入日志平台。
        payload = {
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "duration_ms": round(elapsed_ms, 1),
            "request_id": request_id,
        }
        # 仅走了 get_current_user 的路由有值；公开路由不加该字段
        user_id = getattr(request.state, "user_id", None)
        if user_id is not None:
            payload["user_id"] = user_id

        line = json.dumps(payload, ensure_ascii=False)
        # 慢请求升 warning：级别可过滤，字段仍与普通 access 行一致便于对单
        if payload["duration_ms"] >= SLOW_REQUEST_MS:
            logger.warning(line)
        else:
            logger.info(line)
        return response
