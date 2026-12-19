"""
会话 HTTP 接口：创建与列表。

user_id 只来自 JWT 当前用户，不接受客户端传入，防止越权。
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.conversation import ConversationCreate, ConversationResponse
from app.services.conversation import create_conversation, list_conversations

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.post("", response_model=ConversationResponse)
def create_conversation_api(
    data: ConversationCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return create_conversation(db, user_id=user.id, title=data.title)


@router.get("", response_model=list[ConversationResponse])
def list_conversations_api(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return list_conversations(db, user_id=user.id)
