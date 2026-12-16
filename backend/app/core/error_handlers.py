import logging

from fastapi import Request
from fastapi.responses import JSONResponse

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
