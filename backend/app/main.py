from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.chat import (
    init_chat_dependencies,
    router as chat_router,
    shutdown_chat_dependencies,
)
from app.api.prompt import router as prompt_router
from app.api.knowledge_base import router as knowledge_base_router
from app.api.document import router as document_router
from app.api.document_jobs import router as document_jobs_router
from app.api.tools import router as tools_router
from app.api.settings import router as settings_router
from app.api.health import router as health_router
from app.api.auth import router as auth_router
from app.api.conversation import router as conversation_router

from app.core.database_init import init_database
from app.core.config import settings
from app.core.error_handlers import http_exception_handler, unhandled_exception_handler, validation_exception_handler
from app.middleware.request_logging import RequestLoggingMiddleware

from app.core.redis_client import get_redis


@asynccontextmanager
async def lifespan(app: FastAPI):
    # yield 之前：进程已启动，还没开始处理请求。
    await init_chat_dependencies()
    # 进程级 Redis：启动创建，退出关闭。
    app.state.redis = get_redis()
    try:
        yield
    finally:
        # yield 之后：进程准备退出，关闭启动时打开的连接。
        app.state.redis.close()
        await shutdown_chat_dependencies()


app = FastAPI(
    title="AI Developer Assistant API",
    version="1.0.0",
    lifespan=lifespan,
)

# ⭐ 应用启动时初始化数据库
init_database()

app.add_middleware(
    CORSMiddleware,
    # 白名单来自 settings.CORS_ORIGINS（环境变量可覆盖）。
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # 允许前端 JS 读取这些头（默认非简单响应对脚本不可见）。
    expose_headers=["X-Request-ID", "Retry-After"],
)
# 后注册的中间件更靠外：先拿到请求、最后写访问日志。
app.add_middleware(RequestLoggingMiddleware)

# 422 / 4xx 业务 / 未捕获异常：统一带回 request_id。
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)

# 注册api路由
app.include_router(chat_router)
app.include_router(prompt_router)
app.include_router(knowledge_base_router)
app.include_router(document_router)
app.include_router(document_jobs_router)
app.include_router(tools_router)
app.include_router(settings_router)
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(conversation_router)