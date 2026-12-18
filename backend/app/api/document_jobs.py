"""文档任务队列运维接口（死信重放等）。与按知识库的 Document CRUD 分开。"""

from fastapi import APIRouter, Depends, HTTPException, status
from redis import Redis

from app.api.deps import get_current_user, get_redis_client
from app.core.job_queue import (
    count_document_dead_letter,
    count_document_job,
    document_worker_heartbeat_alive,
    replay_document_dead_letter,
)
from app.models.user import User

router = APIRouter(
    prefix="/document-jobs",
    tags=["DocumentJobs"],
)


@router.get(
    "/stats",
    summary="查看主队列与死信积压",
)
async def get_document_job_stats(
    redis_client: Redis = Depends(get_redis_client),
    _user: User = Depends(get_current_user),
) -> dict:
    """
    解决什么：一眼看到待处理、失败积压，以及 worker 是否近期有心跳。
    pending = 主队列；dead = 死信；worker = ok|stale（与 /ready 同源）。
    """
    return {
        "pending": count_document_job(redis_client),
        "dead": count_document_dead_letter(redis_client),
        "worker": (
            "ok"
            if document_worker_heartbeat_alive(redis_client)
            else "stale"
        ),
    }


@router.get(
    "/dead-letter",
    summary="查看死信队列长度",
)
async def get_dead_letter_stats(
    redis_client: Redis = Depends(get_redis_client),
    _user: User = Depends(get_current_user),
) -> dict:
    """只读：返回 dead 队列条数，不改队列内容。"""
    return {"count": count_document_dead_letter(redis_client)}


@router.post(
    "/dead-letter/replay",
    summary="从死信重放一条任务到主队列",
)
async def replay_dead_letter_api(
    redis_client: Redis = Depends(get_redis_client),
    _user: User = Depends(get_current_user),
) -> dict:
    """
    解决什么：失败进 DLQ 后，可通过 HTTP 可控地再入主队列。
    边界：只搬队列 ID，不改文档 DB 状态；空死信返回 404。
    """
    document_id = replay_document_dead_letter(redis_client)
    if document_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="死信队列为空",
        )
    return {"document_id": document_id, "status": "replayed"}
