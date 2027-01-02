"""文档任务队列运维接口（死信重放等）。与按知识库的 Document CRUD 分开。"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from redis import Redis
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, get_redis_client
from app.core.job_queue import (
    dequeue_document_dead_letter,
    enqueue_document_dead_letter,
    enqueue_document_job,
    list_all_document_dead_letter_ids,
    list_document_dead_letter_ids,
    list_document_job_ids,
    list_document_worker_ids,
    peek_document_dead_letter,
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


def _count_owned_queue_ids(db: Session, user_id: int, document_ids: list[int]) -> int:
    """队列 id 里，只统计文档仍在、且知识库属于当前用户的数量。"""
    if not document_ids:
        return 0
    docs = list_documents_by_ids(db, document_ids)
    owned_kb_ids = _owned_knowledge_base_ids(
        db,
        user_id,
        {doc.knowledge_base_id for doc in docs},
    )
    return sum(1 for doc in docs if doc.knowledge_base_id in owned_kb_ids)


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
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """
    解决什么：一眼看到自己的待处理、失败积压，以及哪些 worker 实例在跳心跳。
    pending / dead 只统计文档仍在、且知识库属于当前用户的队列项。
    幽灵 id 和别人的文档不计入。worker 心跳仍与 /ready 同源。
    """
    pending_ids = list_document_job_ids(redis_client)
    dead_ids = list_all_document_dead_letter_ids(redis_client)
    worker_ids = list_document_worker_ids(redis_client)
    worker_count = len(worker_ids)
    return {
        "pending": _count_owned_queue_ids(db, user.id, pending_ids),
        "dead": _count_owned_queue_ids(db, user.id, dead_ids),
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
    先看死信队头，确认文档存在且属于当前用户后再弹出。

    幽灵项或别人的队头返回 404，不 RPOP、不 LPUSH，避免改共享队列顺序。
    已弹出后若状态不允许或入主队列失败，再塞回死信，避免静默丢任务。
    """
    document_id = peek_document_dead_letter(redis_client)
    if document_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="死信队列为空",
        )

    document = get_document_by_id(db, document_id)
    if document is None:
        # 幽灵项无法确认主人。不弹出、不塞回，避免改共享队列顺序。
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="文档不存在",
        )

    # 别人的队头同样不弹出。主人请用按 id 重放处理自己的失败文档。
    _require_owned_document(db, document, user.id)

    popped_id = dequeue_document_dead_letter(redis_client)
    if popped_id != document_id:
        # 看和弹之间队头变了：若已经弹出，尽量塞回，避免丢任务。
        if popped_id is not None:
            enqueue_document_dead_letter(redis_client, popped_id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="死信队头已变化，请重试",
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
    user: User = Depends(get_current_user),
    limit: int = Query(50, ge=1, le=200),
) -> dict:
    """
    批量清理幽灵死信。

    幽灵项在数据库中已无记录，无法确认属于哪个用户。
    死信队列是全站共用的，普通用户不能删除无法证明属于自己的项。
    因此这里只要求登录，不再改 Redis。

    路由必须在 /dead-letter/{document_id} 之前注册，避免被当成路径参数。
    """
    # user / redis / db / limit 先留在签名里，避免前端改请求；本步故意不使用它们去删队列。
    _ = (redis_client, db, user, limit)
    return {"purged": [], "purged_count": 0}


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
    按文档 id 处理死信清理请求。

    文档仍存在时：
    - 不属于当前用户 → 404
    - 属于当前用户 → 400，提示走 replay
    文档已不存在时无法确认主人，普通用户不能删除共享队列里的幽灵项，同样返回 404。
    """
    # 路由签名保留 Redis 依赖，避免前端或调用方改请求；本步故意不删共享死信。
    _ = redis_client
    document = get_document_by_id(db, document_id)
    if document is None:
        # 幽灵项没有主人信息。与批量清理一样，不改共享死信队列。
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="文档不存在",
        )

    # 先确认主人，再告诉主人「还在，请重放」。顺序反了就会泄露存在性。
    _require_owned_document(db, document, user.id)
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="文档仍存在，请使用 replay 重放，或先删除文档后再清理死信",
    )
