from fastapi import APIRouter, Response, status
from qdrant_client import AsyncQdrantClient
from sqlalchemy import text

from app.core.config import settings
from app.core.database import SessionLocal

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    """
    存活检查。

    只证明 API 进程能响应。
    不检查模型、Qdrant 或数据库，那些留给就绪检查。
    """
    return {
        "success": True,
        "status": "ok",
    }


@router.get("/ready")
async def ready(response: Response):
    """
    就绪检查。

    当前检查数据库和 Qdrant。
    任一项失败返回 503，表示暂时不要把流量切过来。
    """
    checks: dict[str, str] = {}

    try:
        db = SessionLocal()
        try:
            db.execute(text("SELECT 1"))
            checks["database"] = "ok"
        finally:
            db.close()
    except Exception as exc:
        checks["database"] = f"error: {exc}"

    # 探活用短连接，不复用聊天进程里的长连接客户端。
    client = AsyncQdrantClient(
        host=settings.QDRANT_HOST,
        port=settings.QDRANT_PORT,
    )
    try:
        await client.get_collections()
        checks["qdrant"] = "ok"
    except Exception as exc:
        checks["qdrant"] = f"error: {exc}"
    finally:
        await client.close()

    all_ok = all(value == "ok" for value in checks.values())
    if not all_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "success": all_ok,
        "status": "ok" if all_ok else "unavailable",
        "checks": checks,
    }
