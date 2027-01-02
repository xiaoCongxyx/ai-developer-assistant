import logging
import hashlib
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File
from sqlalchemy import select
from sqlalchemy.orm import Session

from redis import Redis

from app.api.deps import get_current_user, get_db, get_redis_client
from app.models.user import User
from app.schemas.document import (
    DocumentCreate,
    DocumentResponse,
    DocumentUpdate,
)
from app.services.document import (
    batch_delete_document,
    create_document,
    delete_document,
    get_document,
    get_documents,
    retry_document,
    update_document,
)
from app.services.knowledge_base import get_knowledge_base_for_user
from app.core.file import (
    MAX_FILE_SIZE,
    validate_file_extension,
    validate_file_size,
)

from app.services.file_storage import get_storage_path, save_upload_file
from app.services.document_indexer import DocumentIndexer
from app.dependencies.indexer import get_document_indexer
from app.core.config import settings
from app.core.job_queue import enqueue_document_job
from app.models.document import Document
from app.constants.document import DocumentStatus

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/knowledge-bases/{knowledge_base_id}/documents",
    tags=["Document"],
)

# ==================== 辅助工具函数 ====================
def _cleanup_file(file_path: str) -> None:
    """辅助清理：静默删除，不抛异常"""
    try:
        storage_path = get_storage_path(file_path)
        if storage_path.exists():
            storage_path.unlink()
    except Exception:
        logger.warning(f"清理文件失败: {file_path}", exc_info=True)

def _require_owned_knowledge_base(
    db: Session,
    knowledge_base_id: int,
    user_id: int,
) -> None:
    """
    确认知识库属于当前用户。

    别人的库和不存在的库都返回 404。
    文档接口先复用这一处检查，避免每个路由各写一遍。
    """
    knowledge_base = get_knowledge_base_for_user(
        db,
        knowledge_base_id,
        user_id=user_id,
    )
    if knowledge_base is None:
        raise HTTPException(
            status_code=404,
            detail="知识库不存在",
        )

# FastAPI 的 Depends 用来处理依赖注入。
#
# 当前这里最典型的依赖就是：
# HTTP Request
#      ↓
# 获取数据库 Session
#      ↓
# Router
#
# 后续还会用 Depends 注入：
# 用户身份
# 权限
# 当前用户
# 等等。


@router.post(
    "",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_document_api(
    knowledge_base_id: int,
    data: DocumentCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    # HTTP 层负责把业务错误转换成 HTTP 错误。
    #
    # Service 层不知道 HTTP 的存在。
    # Service 抛出 ValueError，
    # Router 再转换成 HTTPException。

    # 确保请求中的 knowledge_base_id
    # 与 body 中的 knowledge_base_id 一致。

    if data.knowledge_base_id != knowledge_base_id:
        raise(
            HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Knowledge Base ID 不一致",
            )
        )

    # 只能往当前用户自己的知识库创建文档。
    _require_owned_knowledge_base(db, knowledge_base_id, user.id)

    try:
        return create_document(db, data)
    except ValueError as exc: 
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        )

@router.get(
    "",
    response_model=list[DocumentResponse],
)
def get_documents_api(
    knowledge_base_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    只返回当前用户自己知识库下的文档。
    """
    _require_owned_knowledge_base(db, knowledge_base_id, user.id)
    return get_documents(db, knowledge_base_id)

@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
)
def get_document_api(
    knowledge_base_id: int,
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    读取当前用户自己知识库下的单个文档。

    先确认知识库属于当前用户，再确认文档属于这个知识库。
    任一层失败都返回 404。
    """
    _require_owned_knowledge_base(db, knowledge_base_id, user.id)

    document = get_document(db, knowledge_base_id, document_id)

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document 不存在",
        )

    return document

@router.put(
    "/{document_id}",
    response_model=DocumentResponse,
)
def update_document_api(
    knowledge_base_id: int,
    document_id: int,
    data: DocumentUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    只允许更新当前用户自己知识库下的文档。

    先确认知识库属于当前用户，再确认文档属于这个知识库。
    """
    _require_owned_knowledge_base(db, knowledge_base_id, user.id)

    document = get_document(db, knowledge_base_id, document_id)

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document 不存在",
        )

    return update_document(db, document, data)

@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_document_api(
    knowledge_base_id: int,
    document_id: int,
    db: Session = Depends(get_db),
    indexer: DocumentIndexer = Depends(get_document_indexer),
    user: User = Depends(get_current_user),
):
    """
    只允许删除当前用户自己知识库下的文档。

    先确认知识库属于当前用户，再确认文档属于这个知识库。
    """
    _require_owned_knowledge_base(db, knowledge_base_id, user.id)

    # 1. 校验文档是否属于当前知识库
    document = get_document(db, knowledge_base_id, document_id)

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document 不存在",
        )
    try:
        await delete_document(
            db=db,
            document=document,
            vector_store_service=indexer.vector_store_service,
            collection_name=settings.QDRANT_COLLECTION_NAME
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    
    except Exception:
        logger.exception(
            "删除 Document 失败: document_id=%s",
            document_id,
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Document 删除失败",
        )

    return None

@router.post(
    "/batch-delete",
    status_code=204,
)
async def batch_delete_documents_api(
    knowledge_base_id: int,
    document_ids: list[int],
    db: Session = Depends(get_db),
    indexer: DocumentIndexer = Depends(get_document_indexer),
    user: User = Depends(get_current_user),
):
    """
    只允许批量删除当前用户自己知识库下的文档。
    """
    _require_owned_knowledge_base(db, knowledge_base_id, user.id)

    if not document_ids:
        raise HTTPException(
            status_code=400,
            detail="至少选择一个文档",
        )

    # 去重
    document_ids = list(set(document_ids))

    documents = []

    for document_id in document_ids:
        document = get_document(db, knowledge_base_id, document_id)

        if document is None:
            raise HTTPException(
                status_code=404,
                detail=f"文档不存在：{document_id}",
            )

        documents.append(document)

    try:
        await batch_delete_document(
            db=db, 
            documents=documents, 
            vector_store_service=indexer.vector_store_service, 
            collection_name=settings.QDRANT_COLLECTION_NAME
        )
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error

    return None

@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document_api(
    knowledge_base_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis_client),
    user: User = Depends(get_current_user),
):
    """
    上传文档：落库后把 document_id 推入 Redis 队列。

    解析→分块→向量化由独立 worker 消费（python -m app.worker.document_worker）。
    任何落库失败会清理已写入文件，保证一致性。

    UploadFile 是 FastAPI 处理文件上传的核心类型。
    File(...) 表示：
    这个参数来自 multipart/form-data。
    写操作需要登录。
    """

    # 先确认库属于当前用户，再保存文件，避免越权写入和留下孤儿文件。
    _require_owned_knowledge_base(db, knowledge_base_id, user.id)

    # filename 来自客户端。
    #
    # 这里只把它当作“原始文件名”。
    # 最终保存文件名由后端生成。
    original_filename = file.filename or ""

    if not original_filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="文件名不能为空",
        )

    # =========================
    # 1. 文件类型校验
    # =========================

    try:
        validate_file_extension(original_filename)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    # =========================
    # 2. 保存文件
    # =========================

    try:
        file_path, file_size = await save_upload_file(file, MAX_FILE_SIZE)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="文件保存失败",
        )

    # =========================
    # 3. 文件大小校验
    # =========================

    try:
        validate_file_size(file_size)
    except ValueError as exc:
        # 文件已经保存，但是发现超过大小限制。
        #
        # 不能直接返回错误。
        # 必须删除已经保存的文件。
        #
        # “文件系统和数据库一致性问题”。

        _cleanup_file(file_path)

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    # =========================
    # 4. 计算 SHA-256 并检查重复
    # =========================

    try:
        storage_path = get_storage_path(file_path)
        file_hash = hashlib.sha256(storage_path.read_bytes()).hexdigest()
    except Exception:
        _cleanup_file(file_path)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="文件哈希计算失败",
        )
    # 检查同一知识库是否已存在相同文件
    existing = db.execute(
        select(Document).where(
            Document.knowledge_base_id == knowledge_base_id,
            Document.content_hash == file_hash,
        )
    ).scalar_one_or_none()

    if existing:
        _cleanup_file(file_path)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"该文件已存在于当前知识库（文档ID: {existing.id}）",
        )
    
    # =========================
    # 4. 创建 Document
    # =========================

    document = DocumentCreate(
        knowledge_base_id=knowledge_base_id, 
        name=original_filename, 
        file_type=Path(original_filename).suffix.lower().lstrip("."),
        file_path=file_path,
        file_size=file_size,
        content_hash=file_hash,
    )

    try:
        document = create_document(db, data=document)
    except Exception:
        # 创建失败时数据库里还没有记录，只需删掉已保存的文件
        _cleanup_file(file_path)

        import traceback
        logger.error("Document 创建失败详情:\n%s", traceback.format_exc())
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Document 创建失败",
        )

    # 创建成功后才入队。数据库和 Redis 不是同一个事务
    try:
        enqueue_document_job(redis_client, document.id)
    except Exception:
        logger.exception(
            "文档入队失败：document_id=%s",
            document.id,
        )
        # 新文档还没有向量。入队失败就撤销这次上传，避免留下 pending 且文件已被删的记录
        db.delete(document)
        db.commit()
        _cleanup_file(file_path)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="文档已保存但入队失败，请重新上传",
        )

    db.refresh(document)

    return document


@router.post(
    "/{document_id}/retry",
    response_model=DocumentResponse,
)
async def retry_document_api(
    knowledge_base_id: int,
    document_id: int,
    db: Session = Depends(get_db),
    redis_client: Redis = Depends(get_redis_client),
    user: User = Depends(get_current_user),
):
    """
    重试失败文档，或重新处理已完成文档。

    处理流程：
    1. 校验文档是否属于当前知识库
    2. 只允许 failed / completed 进入重新排队
    3. 重置文档状态为 pending
    4. 清除错误信息
    5. 重新入队，由 document_worker 消费

    pending / processing 由队列和 worker 占用，用户接口不能再提交。
    死信重放仍走 retry_document，因为它需要恢复卡在 processing 的任务。

    写操作需要登录。
    只能操作当前用户自己知识库下的文档。
    """

    _require_owned_knowledge_base(db, knowledge_base_id, user.id)

    # 1. 查询文档，并校验知识库归属
    document = get_document(
        db=db, 
        knowledge_base_id=knowledge_base_id, 
        document_id=document_id
    )

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="文档不存在",
        )

    # 用户接口只接受失败或已完成。处理中的文档如果被再次入队，
    # 可能和正在跑的 worker 抢同一份任务。
    if document.status not in {
        DocumentStatus.FAILED.value,
        DocumentStatus.COMPLETED.value,
    }:
        raise HTTPException(
            status_code=400,
            detail="只有失败或已完成的文档可以重新处理",
        )
    
    # 入队失败时要退回这个状态，否则文档会停在 pending，用户接口又不能重试 pending
    previous_status = document.status
    previous_error_message = document.error_message
    previous_processed_at = document.processed_at

    # 2. 重置文档状态
    try:
        document = retry_document(db=db, document=document)
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error

    # 3. 重新入队。数据库和 Redis 不是同一个事务，入队失败要补偿
    try:
        enqueue_document_job(redis_client, document.id)
    except Exception:
        logger.exception(
            "文档重新入队失败：document_id=%s",
            document.id,
        )
        document.status = previous_status
        document.error_message = previous_error_message
        document.processed_at = previous_processed_at
        db.commit()
        raise HTTPException(
            status_code=500,
            detail="文档重新入队失败，请稍后再试",
        )

    return document
