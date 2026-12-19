from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.schemas.chat import ChatRequest, ChatResponse
from app.services.chat import chat, chat_stream

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.services.chat_service import ChatService
from app.services.conversation import add_message
from app.services.embedding import EmbeddingService
from app.services.retrieval import RetrievalService
from app.services.prompt_builder import PromptBuilder
from app.services.vector_store import VectorStoreService
from app.core.config import settings
from app.providers.qdrant_vector_store import QdrantVectorStore
from app.providers.siliconflow_embedding import SiliconFlowEmbeddingProvider
from app.services.tools import set_retrieval_service

router = APIRouter()

# 进程级 Qdrant 客户端。只在启动时创建，退出时关闭。
_vector_store: QdrantVectorStore | None = None


async def init_chat_dependencies() -> None:
    """
    进程启动时准备检索依赖，整个进程只建一次。

    Qdrant 客户端和 Embedding 客户端都持有网络连接，
    不能放进每一次 /chat 请求里重建。
    """
    global _vector_store
    embedding_provider = SiliconFlowEmbeddingProvider()
    embedding_service = EmbeddingService(embedding_provider)
    # 地址统一走配置，避免和 /ready、indexer 各写一套。
    _vector_store = QdrantVectorStore(
        host=settings.QDRANT_HOST,
        port=settings.QDRANT_PORT,
    )
    vector_store_service = VectorStoreService(_vector_store)
    retrieval_service = RetrievalService(
        embedding_service=embedding_service,
        vector_store_service=vector_store_service,
    )
    set_retrieval_service(retrieval_service)


async def shutdown_chat_dependencies() -> None:
    """进程退出时关闭 Qdrant 连接。"""
    global _vector_store
    if _vector_store is not None:
        await _vector_store.close()
        _vector_store = None


def get_chat_service() -> ChatService:
    """
    每次请求只组装聊天服务。

    检索服务已在启动时交给工具模块，这里不能再 set_retrieval_service，
    否则并发请求会互相覆盖全局实例。
    """
    return ChatService(PromptBuilder())


@router.post("/chat", response_model=ChatResponse)
async def chat_api(
    request: ChatRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    一次性问答接口：检索 → 生成 → 完整返回。

    需要登录，避免匿名刷模型与检索。
    可选 conversation_id：成功后把本轮 user/assistant 写入会话。
    """

    chat_service = get_chat_service()
    content, references = await chat_service.chat(
        db=db,
        message=request.message,
        history=request.history,
        knowledge_base_id=request.knowledge_base_id
    )

    if request.conversation_id is not None:
        try:
            add_message(
                db,
                conversation_id=request.conversation_id,
                user_id=user.id,
                role="user",
                content=request.message,
            )
            add_message(
                db,
                conversation_id=request.conversation_id,
                user_id=user.id,
                role="assistant",
                content=content,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(exc),
            ) from exc

    return ChatResponse(
      success=True,
      content=content,
      references=references,
    )

@router.post('/chat/stream')
async def chat_stream_api(
    request: ChatRequest,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """
    流式问答接口：逐字返回，响应更快、体验更好。

    与非流式同一鉴权策略。
    """

    chat_service = get_chat_service()
    
    return StreamingResponse(
        chat_service.chat_stream(
            db=db,
            message=request.message,
            history=request.history,
            knowledge_base_id=request.knowledge_base_id
        ),
        media_type="text/plain",
    )