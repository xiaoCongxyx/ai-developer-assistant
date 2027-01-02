"""文档任务队列运维接口（死信重放等）。与按知识库的 Document CRUD 分开。"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from redis import Redis
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, get_redis_client
from app.core.job_queue import (
    count_document_dead_letter,
    count_document_job,
    dequeue_document_dead_letter,
    enqueue_document_dead_letter,
    enqueue_document_job,
    list_document_dead_letter_ids,
    list_document_worker_ids,
    remove_document_dead_letter,
)
from app.models.user import User
from app.services.document import (
    get_document_by_id,
    list_documents_by_ids,
    retry_document,
)
from app.services.knowledge_base import get_knowledge_base_for_user

router = APIRouter(
    prefix="/document-jobs",
    tags=["DocumentJobs"],
)


def _owned_knowledge_base_ids(db: Session, user_id: int, knowledge_base_ids: set[int]) -> set[int]:
    """从一批知识库 id 里，只留下属于当前用户的。"""
    owned: set[int] = set()
    for knowledge_base_id in knowledge_base_ids:
        if get_knowledge_base_for_user(db, knowledge_base_id, user_id) is not None:
            owned.add(knowledge_base_id)
    return owned


def _require_owned_document(db: Session, document, user_id: int) -> None:
    """文档所属知识库必须属于当前用户，否则按不存在处理。"""
    if get_knowledge_base_for_user(db, document.knowledge_base_id, user_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="文档不存在",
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
    解决什么：一眼看到待处理、失败积压，以及哪些 worker 实例在跳心跳。
    pending / dead / worker / worker_count / worker_ids 与 /ready 同源。
    """
    worker_ids = list_document_worker_ids(redis_client)
    worker_count = len(worker_ids)
    return {
        "pending": count_document_job(redis_client),
        "dead": count_document_dead_letter(redis_client),
        "worker": "ok" if worker_count > 0 else "stale",
        "worker_count": worker_count,
        "worker_ids": worker_ids,
    }


@router.get(
    "/dead-letter",
    summary="查看死信积压与文档摘要",
)
async def get_dead_letter_stats(
    redis_client: Redis = Depends(get_redis_client),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    limit: int = Query(50, ge=1, le=200),
) -> dict:
    """
    只读：返回当前用户自己知识库下的死信摘要，不弹出。
    文档已不存在的幽灵 id 不返回，因为无法判断主人。
    """
    ids = list_document_dead_letter_ids(redis_client, limit=limit)
    docs = {d.id: d for d in list_documents_by_ids(db, ids)}
    owned_ids = _owned_knowledge_base_ids(
        db,
        user.id,
        {doc.knowledge_base_id for doc in docs.values()},
    )

    items: list[dict] = []
    visible_ids: list[int] = []
    for document_id in ids:
        doc = docs.get(document_id)
        if doc is None or doc.knowledge_base_id not in owned_ids:
            continue
        visible_ids.append(document_id)
        error = doc.error_message or ""
        items.append(
            {
                "document_id": doc.id,
                "knowledge_base_id": doc.knowledge_base_id,
                "name": doc.name,
                "status": doc.status,
                "error_message": error[:200] or None,
                "missing": False,
            }
        )
    return {
        "count": len(visible_ids),
        "document_ids": visible_ids,
        "items": items,
    }


@router.post(
    "/dead-letter/replay",
    summary="死信重放：重置状态并入主队列",
)
async def replay_dead_letter_api(
    redis_client: Redis = Depends(get_redis_client),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """
    从死信弹出一条：重置文档为 pending 后入主队列。

    文档不存在或状态不允许时，把 id 塞回死信并返回 4xx，避免静默丢任务。
    """
    document_id = dequeue_document_dead_letter(redis_client)
    if document_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="死信队列为空",
        )

    document = get_document_by_id(db, document_id)
    if document is None:
        enqueue_document_dead_letter(redis_client, document_id)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="文档不存在",
        )

    try:
        _require_owned_document(db, document, user.id)
    except HTTPException:
        enqueue_document_dead_letter(redis_client, document_id)
        raise

    try:
        retry_document(db=db, document=document)
    except ValueError as error:
        enqueue_document_dead_letter(redis_client, document_id)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error

    try:
        enqueue_document_job(redis_client, document_id)
    except Exception:
        # 已经离开死信，入主队列失败必须放回去，否则任务会丢
        enqueue_document_dead_letter(redis_client, document_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="死信重放入队失败，请稍后再试",
        )

    return {"document_id": document_id, "status": "replayed"}


@router.post(
    "/dead-letter/{document_id}/replay",
    summary="按文档 id 从死信重放一条",
)
async def replay_dead_letter_by_id(
    document_id: int,
    redis_client: Redis = Depends(get_redis_client),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """
    指定 id 重放：从死信 LREM 掉该 id → 重置 pending → 入主队列。

    与 FIFO replay 互补：运维可挑一条失败文档处理，不必先弹出队头。
    文档不存在或状态不允许时：若已从死信删掉则尽量塞回，避免静默丢任务。
    """
    document = get_document_by_id(db, document_id)
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="文档不存在（幽灵项请用清除，不要重放）",
        )

    _require_owned_document(db, document, user.id)

    removed = remove_document_dead_letter(redis_client, document_id)
    if removed == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="死信中不存在该 document_id",
        )

    try:
        retry_document(db=db, document=document)
    except ValueError as error:
        enqueue_document_dead_letter(redis_client, document_id)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error

    try:
        enqueue_document_job(redis_client, document_id)
    except Exception:
        enqueue_document_dead_letter(redis_client, document_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="死信重放入队失败，请稍后再试",
        )

    return {"document_id": document_id, "status": "replayed"}


@router.post(
    "/dead-letter/purge-missing",
    summary="批量清理死信中的幽灵 document_id",
)
async def purge_missing_dead_letter(
    redis_client: Redis = Depends(get_redis_client),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
    limit: int = Query(50, ge=1, le=200),
) -> dict:
    """
    只清理 DB 已不存在的 id；仍存在的保留给 replay。

    路由必须在 /dead-letter/{document_id} 之前注册，避免被当成路径参数。
    """
    ids = list_document_dead_letter_ids(redis_client, limit=limit)
    existing = {d.id for d in list_documents_by_ids(db, ids)}
    purged: list[dict] = []
    for document_id in ids:
        if document_id in existing:
            continue
        removed = remove_document_dead_letter(redis_client, document_id)
        if removed:
            purged.append({"document_id": document_id, "removed": removed})
    return {"purged": purged, "purged_count": len(purged)}


@router.delete(
    "/dead-letter/{document_id}",
    summary="从死信移除指定文档 id",
)
async def remove_dead_letter_item(
    document_id: int,
    redis_client: Redis = Depends(get_redis_client),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """
    清理幽灵死信项（DB 已无的 document_id）。

    文档仍存在时：
    - 不属于当前用户 → 404，避免用 400 泄露「这个 id 的文档还在」
    - 属于当前用户 → 400，提示走 replay，避免误丢可重试任务
    文档已不存在时无法判断主人，只按死信里是否还有这个 id 处理。
    """
    document = get_document_by_id(db, document_id)
    if document is not None:
        # 先确认主人，再告诉主人「还在，请重放」。顺序反了就会泄露存在性。
        _require_owned_document(db, document, user.id)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="文档仍存在，请使用 replay 重放，或先删除文档后再清理死信",
        )
    removed = remove_document_dead_letter(redis_client, document_id)
    if removed == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="死信中不存在该 document_id",
        )
    return {"document_id": document_id, "removed": removed}
