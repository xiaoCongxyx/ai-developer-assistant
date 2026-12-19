from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.schemas.document import DocumentCreate, DocumentUpdate
from app.models.document import Document
from app.models.knowledge_base import KnowledgeBase
from app.services.vector_store import VectorStoreService
from app.services.file_storage import get_storage_path
import logging

from app.constants.document import DocumentStatus
from app.services.document_status import DocumentStatusTransition

logger = logging.getLogger(__name__)


def create_document(db: Session, data: DocumentCreate) -> Document:
    """
    创建 Document
    """

    # 跨表业务校验
    #
    # Document 必须属于一个已经存在的 KnowledgeBase。
    # 所以创建 Document 之前，先检查父资源是否存在。
    result = db.execute(
        select(KnowledgeBase).where(
            KnowledgeBase.id == data.knowledge_base_id
        )
    )

    knowledge_base = result.scalar_one_or_none()

    if knowledge_base is None:
        # Service 层这里暂时先使用 ValueError。
        #
        # 为什么不是 HTTPException？
        # 因为 Service 负责业务逻辑，
        # 不应该强依赖 HTTP。
        raise ValueError("Knowledge Base 不存在")

    # 创建Document orm 对象
    document = Document(
        knowledge_base_id=data.knowledge_base_id,
        name=data.name,
        file_type=data.file_type,
        file_path=data.file_path,
        file_size=data.file_size,
        content_hash=data.content_hash,
    )

    db.add(document)
    db.commit()
    db.refresh(document)

    return document

def get_documents(db: Session, knowledge_base_id: int) -> list[Document]:
    """
    获取 所有 Document
    """

    # Document 是属于某个 KnowledgeBase 的，
    # 所以列表查询必须带 knowledge_base_id。
    result = db.execute(
      select(Document)
      .where(Document.knowledge_base_id == knowledge_base_id)
      .order_by(Document.created_at.desc())
    )

    return list(result.scalars().all())

def get_document(db: Session, knowledge_base_id: int, document_id: int) -> Document | None:
    """
    双重校验查询 —— 存在性 + 归属关系，防越权。
    企业实践：后续加用户/租户隔离只需改此一处
    """
    # 嵌套路由必须同时校验：
    #
    # 1. Document 是否存在
    # 2. Document 是否属于当前 KnowledgeBase
    #
    # 不能只通过 document_id 查询。
    #
    # 这种查询实际上也是一种数据隔离。
    # 后续做权限系统、多租户系统时，这个思想非常重要。
    if knowledge_base_id <= 0 or document_id <= 0:
        return None

    result = db.execute(
      select(Document).where(
        Document.id == document_id,
        Document.knowledge_base_id == knowledge_base_id
      )
    )

    return result.scalar_one_or_none()


def get_document_by_id(db: Session, document_id: int) -> Document | None:
    """
    仅按 document_id 查询（死信重放等跨知识库运维场景）。

    与 get_document 不同：不做 knowledge_base 归属校验。
    嵌套业务路由仍应优先用 get_document，防越权。
    """
    if document_id <= 0:
        return None
    return db.execute(
        select(Document).where(Document.id == document_id)
    ).scalar_one_or_none()


def list_documents_by_ids(db: Session, document_ids: list[int]) -> list[Document]:
    """按 id 批量取文档；顺序不保证与入参一致，由调用方再对齐。"""
    if not document_ids:
        return []
    result = db.execute(
        select(Document).where(Document.id.in_(document_ids))
    )
    return list(result.scalars().all())


def retry_document(db: Session, document: Document) -> Document:
    """
    重置失败文档，准备重新处理。

    这个方法只负责修改数据库中的任务状态，
    不负责执行解析、分块、Embedding 和向量入库。

    状态修改与后台任务执行分离，
    便于测试、维护和后续扩展任务队列。
    """

    # 1. 基础 ID 校验
    if document.id <= 0:
        raise ValueError("Document ID 必须是正整数")

    current_status = DocumentStatus(document.status)
    new_status = DocumentStatusTransition.transition(current_status, target=DocumentStatus.PENDING)

    document.status = new_status.value
    # 列是 NOT NULL + 默认 ""；写 None 会在 commit 时触发数据库约束错误。
    document.error_message = ""
    # 重新排队：清空上次完成时间，避免运维看到旧 processed_at
    document.processed_at = None

    try:
        # 5. 提交事务
        db.commit()

        # 6. 刷新对象，确保返回最新数据库数据
        db.refresh(document)

        logger.info(
            "文档重试状态重置成功：document_id=%s",
            document.id,
        )

        return document

    except Exception:
        db.rollback()

        logger.exception(
            "文档重试状态重置失败：document_id=%s",
            document.id,
        )

        raise



def update_document(db: Session, document: Document, data: DocumentUpdate) -> Document:
    """
    更新 Document
    """

    # 当前阶段：
    # 只允许修改文档名称。
    #
    # knowledge_base_id、file_path、file_type 等字段
    # 暂时不允许通过普通更新接口修改。
    document.name = data.name

    db.commit()
    db.refresh(document)

    return document

async def delete_document(
    db: Session, 
    document: Document,
    vector_store_service: VectorStoreService,
    collection_name: str
) -> None:
    """
    删除文档及其关联资源。

    删除流程：
    1. 删除 Qdrant 中的文档向量
    2. 删除本地文件
    3. 删除数据库中的 Document
    """

    if document.id <= 0:
        raise ValueError("Document ID 必须是正整数")
    if not collection_name.strip():
        raise ValueError("集合名称不能为空")

    document_id = document.id
    file_path = document.file_path
    
    try:
        # 1. 删除文档对应的全部向量  删除 Qdrant 向量
        await vector_store_service.delete_document_vectors(
            collection_name=collection_name,
            document_id=document_id
        )

        # 2. 删除本地文件
        if file_path:
            storage_path = get_storage_path(file_path)

            if storage_path.exists():
                storage_path.unlink()

                logger.info(
                    "本地文件删除成功：document_id=%s, path=%s",
                    document_id,
                    file_path,
                )

        # 3. 删除数据库中的 Document
        db.delete(document)
        db.commit()

        logger.info(
            "文档删除成功：document_id=%s",
            document_id,
        )

    except Exception:
        db.rollback()

        logger.exception(
            "文档删除失败：document_id=%s",
            document_id,
        )

        raise


async def batch_delete_document(
    db: Session,
    documents: list[Document],
    vector_store_service: VectorStoreService,
    collection_name: str
):
    """
    批量删除文档。

    删除顺序：
    1. 删除向量数据
    2. 删除本地文件
    3. 删除数据库记录
    """

    if not documents:
        raise ValueError("没有需要删除的文档")

    try:
        for document in documents:
            if document.id <= 0:
                raise ValueError(
                    f"无效的文档 ID：{document.id}"
                )

            # 1. 删除Qdrant向量
            await vector_store_service.delete_document_vectors(
                collection_name=collection_name, 
                document_id=document.id
            )

            # 2. 删除本地文件
            if document.file_path:
                file_path = get_storage_path(document.file_path)

                if file_path.exists():
                    file_path.unlink()

            # 3. 删除数据库记录
            db.delete(document)
        
        db.commit()

        logger.info(
            "批量删除文档成功，数量：%d",
            len(documents),
        )
    except Exception:
        # 删除失败 回滚数据库事务，不能回滚 Qdrant 和文件系统
        db.rollback()

        logger.exception(
            "批量删除文档失败"
        )

        raise


def mark_document_failed(db: Session, document: Document, error_message: str) -> Document:
    """
    将正在处理的文档标记为失败。

    只有 PROCESSING → FAILED 才允许执行。
    状态转换统一经过 DocumentStatusTransition。
    """
    
    if document.id <= 0:
        raise ValueError("Document ID 必须是正整数")
    current_status = DocumentStatus(document.status)
    new_status = DocumentStatusTransition.transition(current=current_status, target=DocumentStatus.FAILED)

    document.status = new_status.value
    document.error_message = error_message[:200]
    document.processed_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(document)

    logger.info(
        "文档处理失败状态已更新：document_id=%s",
        document.id,
    )

    return document

def start_document_processing(db: Session, document_id: int) -> Document | None:
    """
    将 pending 文档原子地转换为 processing。

    只有 pending 状态的文档才能成功转换。
    """

    if document_id <= 0:
        return None

    # 1. 先查：只取状态为 pending 的文档
    # 原子性：数据库层面过滤，防止并发冲突
    statement = select(Document).where(
        Document.id == document_id,
        Document.status == DocumentStatus.PENDING.value,
    )
    document = db.execute(statement).scalar_one_or_none()

    if document is None:
        logger.debug(
            "无需处理：文档不存在或状态非 pending，document_id=%s",
            document_id,
        )
        return None

    # 2. 状态机校验（双重保险，也可只依赖数据库过滤）
    current_status = DocumentStatus(document.status)
    new_status = DocumentStatusTransition.transition(
        current=current_status,
        target=DocumentStatus.PROCESSING,
    )

    # 3. 赋值并提交
    document.status = new_status.value

    db.commit()
    db.refresh(document)

    logger.info(
        "文档状态切换为 processing：document_id=%s",
        document_id,
    )

    return document

def document_exists(db: Session, document_id: int) -> bool:
    """
    查询 document_id 这条记录是否还存在
    """
    statement = select(Document.id).where(Document.id == document_id)

    return db.execute(statement).scalar_one_or_none() is not None