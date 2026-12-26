import logging

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.exceptions import RequestValidationError

logger = logging.getLogger("app.error")


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """未捕获异常：日志带 request_id，响应也带回便于前端对单。"""
    request_id = getattr(request.state, "request_id", None) or "unknown"
    logger.exception(
        "unhandled_error request_id=%s path=%s",
        request_id,
        request.url.path,
    )
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "detail": "Internal Server Error",
            "request_id": request_id,
        },
        headers={"X-Request-ID": request_id},
    )


async def http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    """预期内错误：保留原 status/detail，补上 request_id 便于对日志。

    注册 Starlette 的 HTTPException 基类，这样 FastAPI 的 HTTPException
    与框架自己的 404 都能进同一处理器。
    """
    request_id = getattr(request.state, "request_id", None) or "unknown"
    content = {"detail": exc.detail, "request_id": request_id}
    # 保留业务抛出的头（如限流 Retry-After），再补上对单用的 X-Request-ID
    headers = dict(exc.headers or {})
    headers["X-Request-ID"] = request_id
    return JSONResponse(
        status_code=exc.status_code,
        content=content,
        headers=headers,
    )

async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """参数/体校验失败：保留 422 与 errors，补上 request_id。"""
    request_id = getattr(request.state, "request_id", None) or "unknown"
    return JSONResponse(
        status_code=422,
        content={
            "detail": exc.errors(),
            "request_id": request_id,
        },
        headers={"X-Request-ID": request_id},
    )
