from fastapi import APIRouter, Response, status
from openai import AsyncOpenAI
from qdrant_client import AsyncQdrantClient
from sqlalchemy import text

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.redis_client import get_redis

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

    当前检查包含数据库、Qdrant、LLM、Redis。
    任一项失败返回 503，表示暂时不要把流量切过来。
    """
    checks: dict[str, str] = {}

    try:
        db = SessionLocal()
        try:
            db.execute(text("SELECT 1")) # 查询数据库是否正常
            checks["database"] = "ok" # 数据库正常
        finally:
            db.close()
    except Exception as exc:
        checks["database"] = f"error: {exc}" # 数据库异常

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

    # 只探测「网关和密钥是否可用」，不发真实对话，避免就绪检查烧 token。
    llm_client = AsyncOpenAI(
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        timeout=5.0,
    )
    try:
        await llm_client.models.list() # 查询 LLM 是否正常
        checks["llm"] = "ok"
    except Exception as exc:
        # 错误信息不要带回完整密钥；str(exc) 通常也不含 key，但仍只记简短原因。
        checks["llm"] = f"error: {exc}" # LLM 异常
    finally:
        await llm_client.close()

    # Redis 探活：ping 即可，不读写业务 key。
    redis_client = get_redis()
    try:
        redis_client.ping()
        checks["redis"] = "ok"
    except Exception as exc:
        checks["redis"] = f"error: {exc}"
    finally:
        redis_client.close()

    all_ok = all(value == "ok" for value in checks.values())
    if not all_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "success": all_ok,
        "status": "ok" if all_ok else "unavailable",
        "checks": checks,
    }
