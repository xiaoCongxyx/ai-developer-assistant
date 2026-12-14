from fastapi import APIRouter, Response, status
from sqlalchemy import text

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
def ready(response: Response):
    """
    就绪检查。

    当前只验证数据库能执行一条简单查询。
    数据库不可用时返回 503，表示暂时不要把流量切过来。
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

    all_ok = all(value == "ok" for value in checks.values())
    if not all_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "success": all_ok,
        "status": "ok" if all_ok else "unavailable",
        "checks": checks,
    }
