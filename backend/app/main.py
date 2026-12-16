from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from app.api.chat import (
    init_chat_dependencies,
    router as chat_router,
    shutdown_chat_dependencies,
)
from app.api.prompt import router as prompt_router
from app.api.knowledge_base import router as knowledge_base_router
from app.api.document import router as document_router
from app.api.tools import router as tools_router
from app.api.settings import router as settings_router
from app.api.health import router as health_router
from app.api.auth import router as auth_router

from app.core.database_init import init_database


@asynccontextmanager
async def lifespan(app: FastAPI):
    # yield 之前：进程已启动，还没开始处理请求。
    await init_chat_dependencies()
    yield
    # yield 之后：进程准备退出，关闭启动时打开的连接。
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
    # 开发：Vite 5173；Compose web：8080。localhost 与 127.0.0.1 视为不同源。
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8080",
        "http://127.0.0.1:8080",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]  
)

# 注册api路由
app.include_router(chat_router)
app.include_router(prompt_router)
app.include_router(knowledge_base_router)
app.include_router(document_router)
app.include_router(tools_router)
app.include_router(settings_router)
app.include_router(health_router)
app.include_router(auth_router)