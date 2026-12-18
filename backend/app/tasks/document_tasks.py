import logging
from typing import Optional

from sqlalchemy.orm import Session
from sqlalchemy import select

from app.core.database import SessionLocal
from app.services.document import get_document, mark_document_failed, start_document_processing
from app.models.document import Document
from app.services.document_processor import process_document
from app.dependencies.indexer import get_document_indexer
from app.core.config import settings
from app.constants.document import DocumentStatus

logger = logging.getLogger(__name__)


def _get_document_safe(
    db: Session,
    document_id: int,
) -> Optional["Document"]:
    """
    安全获取文档 —— 先查基本归属：
    1. 查到文档 → 补充 kb_id 再走校验查询
    2. 未查到 / 校验不通过 → 返回 None
    """
    # 临时用基础查询拿到 kb_id
    basic_doc = db.scalar(
        select(Document).where(Document.id == document_id)
    )
    if basic_doc is None:
        return None

    # 用带归属校验的接口统一验证
    return get_document(
        db=db,
        knowledge_base_id=basic_doc.knowledge_base_id,
        document_id=document_id,
    )

async def process_document_task(document_id: int) -> None:
    """
    后台处理文档任务。
    流程：校验存在 → 解析 → 分块 → 向量化 → 入库索引
    异常全捕获，不崩溃、完整日志
    """

    if document_id <= 0:
        logger.warning("无效的 document_id: %s", document_id)
        return

    # 上下文管理器自动关闭，finally 不再遗漏
    with SessionLocal() as db:
        document: Optional[Document] = None
        try:
            # 1. 安全获取文档（含归属校验
            document = _get_document_safe(db=db, document_id=document_id)
            if document is None:
                logger.warning(
                    "后台处理失败：文档不存在，document_id=%s",
                    document_id,
                )
                return

            # 2. 原子切换状态：pending → processing
            # 只在原状态为 pending 时成功，防止重复处理
            document = start_document_processing(db, document_id)
            if document is None:
                logger.info(
                    "后台处理跳过：状态非 pending（已在处理/失败/完成），document_id=%s",
                    document_id,
                )
                return

            # 3. 获取索引器（与 API 端单例完全一致）
            document_indexer = get_document_indexer()

            # Retry / Reprocess 前先清理旧向量，
            # 避免同一个 Document 在 Qdrant 中产生重复向量。
            await document_indexer.vector_store_service.delete_document_vectors(collection_name=settings.QDRANT_COLLECTION_NAME, document_id=document.id)
            
            # 4. 执行完整处理流水线
            # Task 只负责任务编排，
            # 不应该把解析、分块、Embedding、向量入库
            # 等业务逻辑全部塞进这里。
            await process_document(db=db, document=document, document_indexer=document_indexer)

            logger.info(
                "后台文档处理成功：document_id=%s",
                document_id,
            )

        except Exception as e:
            logger.exception(
                "后台文档处理失败：document_id=%s",
                document_id,
            )

            # Task 层可能在 process_document() 之前就发生异常，
            # process_document() 内部已经负责自己的业务异常。
            # Task 层这里只负责兜底处理 process_document() 之外的异常。
            # 例如 Indexer 初始化、Qdrant 连接等异常。
            #
            # 此时 document 可能已经是 PROCESSING，
            # 必须避免文档永久卡在 PROCESSING。
            if document is not None and document.status == DocumentStatus.PROCESSING.value:
                try:
                    mark_document_failed(db=db, document=document, error_message=str(e))
                except Exception:
                    logger.exception(
                        "更新文档失败状态失败：document_id=%s",
                        document_id,
                    )
            # 重新抛出，让 worker 写入死信队列；跳过/不存在等正常 return 不进死信。
            raise
