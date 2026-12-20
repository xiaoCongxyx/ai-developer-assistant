from fastapi import APIRouter, Depends, Response, status
from openai import AsyncOpenAI
from qdrant_client import AsyncQdrantClient
from redis import Redis
from sqlalchemy import text

from app.api.deps import get_redis_client
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.job_queue import (
    count_document_dead_letter,
    count_document_job,
    list_document_worker_ids,
)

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
async def ready(
    response: Response,
    redis_client: Redis = Depends(get_redis_client),
):
    """
    就绪检查。

    当前检查包含数据库、Qdrant、LLM、Redis。
    任一项失败返回 503，表示暂时不要把流量切过来。

    另附 queue（pending/dead/worker/worker_count/worker_ids）为软指标：
    积压或 worker stale 都不单独导致 503。
    """
    checks: dict[str, str] = {}
    queue: dict = {}

    try:
        db = SessionLocal()
        try:
            db.execute(text("SELECT 1")) # 查询数据库是否正常
            checks["database"] = "ok" # 数据库正常
        finally:
            db.close()
    except Exception as exc:
        checks["database"] = f"error: {exc}" # 数据库异常

    # Qdrant/LLM 探活用短连接，不复用业务长连接客户端。
    client = AsyncQdrantClient(
        host=settings.QDRANT_HOST,
        port=settings.QDRANT_PORT,
        prefer_grpc=settings.QDRANT_PREFER_GRPC,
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

    # Redis：复用 lifespan 客户端 ping，验证业务真实依赖路径。
    try:
        redis_client.ping()
        checks["redis"] = "ok"
        # 软指标：不参与 all_ok / 503。积压大 ≠ API 不可用。
        try:
            worker_ids = list_document_worker_ids(redis_client)
            worker_count = len(worker_ids)
            queue = {
                "pending": count_document_job(redis_client),
                "dead": count_document_dead_letter(redis_client),
                "worker": "ok" if worker_count > 0 else "stale",
                "worker_count": worker_count,
                "worker_ids": worker_ids,
            }
        except Exception as exc:
            queue = {"error": str(exc)}
    except Exception as exc:
        checks["redis"] = f"error: {exc}"
        queue = {"error": "redis unavailable"}

    all_ok = all(value == "ok" for value in checks.values())
    if not all_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "success": all_ok,
        "status": "ok" if all_ok else "unavailable",
        "checks": checks,
        "queue": queue,
    }
