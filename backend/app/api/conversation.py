"""
会话 HTTP 接口：创建、列表、追加/拉取消息。

user_id 只来自 JWT 当前用户；越权统一映射为 404，减少探测他人资源。
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.conversation import (
    ConversationCreate,
    ConversationResponse,
    ConversationUpdate,
    MessageCreate,
    MessageResponse,
)
from app.services.conversation import (
    add_message,
    create_conversation,
    delete_conversation,
    list_conversations,
    list_messages,
    rename_conversation,
)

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


@router.post("/{conversation_id}/messages", response_model=MessageResponse)
def add_message_api(
    conversation_id: int,
    data: MessageCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return add_message(
            db,
            conversation_id=conversation_id,
            user_id=user.id,
            role=data.role,
            content=data.content,
        )
    except ValueError as exc:
        detail = str(exc)
        code = (
            status.HTTP_404_NOT_FOUND
            if "无权" in detail or "不存在" in detail
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=code, detail=detail) from exc


@router.get("/{conversation_id}/messages", response_model=list[MessageResponse])
def list_messages_api(
    conversation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return list_messages(
            db,
            conversation_id=conversation_id,
            user_id=user.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation_api(
    conversation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        delete_conversation(
            db,
            conversation_id=conversation_id,
            user_id=user.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.patch("/{conversation_id}", response_model=ConversationResponse)
def rename_conversation_api(
    conversation_id: int,
    data: ConversationUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return rename_conversation(
            db,
            conversation_id=conversation_id,
            user_id=user.id,
            title=data.title,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
