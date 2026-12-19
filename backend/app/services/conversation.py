"""
会话业务层：创建、列表、追加消息。

所有读写都带 user_id；先校验会话归属，再动消息，防止越权。
"""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation, Message

ALLOWED_ROLES = frozenset({"user", "assistant", "system", "tool"})


def create_conversation(
    db: Session,
    user_id: int,
    title: str = "新对话",
) -> Conversation:
    if user_id <= 0:
        raise ValueError("user_id 必须是正整数")
    title = (title or "新对话").strip()[:200] or "新对话"

    conversation = Conversation(user_id=user_id, title=title)
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


def list_conversations(db: Session, user_id: int) -> list[Conversation]:
    """只返回当前用户的会话，按更新时间倒序。"""
    if user_id <= 0:
        raise ValueError("user_id 必须是正整数")

    result = db.execute(
        select(Conversation)
        .where(Conversation.user_id == user_id)
        .order_by(Conversation.updated_at.desc())
    )
    return list(result.scalars().all())


def get_conversation_for_user(
    db: Session,
    conversation_id: int,
    user_id: int,
) -> Conversation | None:
    if conversation_id <= 0 or user_id <= 0:
        raise ValueError("id 必须是正整数")
    result = db.execute(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


def add_message(
    db: Session,
    conversation_id: int,
    user_id: int,
    role: str,
    content: str,
) -> Message:
    conversation = get_conversation_for_user(db, conversation_id, user_id)
    if conversation is None:
        raise ValueError("会话不存在或无权访问")
    if role not in ALLOWED_ROLES:
        raise ValueError(f"role 无效: {role}")
    content = (content or "").strip()
    if not content and role != "assistant":
        raise ValueError("content 不能为空")

    message = Message(
        conversation_id=conversation.id,
        role=role,
        content=content,
    )
    conversation.updated_at = datetime.now(timezone.utc)
    db.add(message)
    db.commit()
    db.refresh(message)
    return message


def list_messages(
    db: Session,
    conversation_id: int,
    user_id: int,
) -> list[Message]:
    conversation = get_conversation_for_user(db, conversation_id, user_id)
    if conversation is None:
        raise ValueError("会话不存在或无权访问")
    result = db.execute(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.id.asc())
    )
    return list(result.scalars().all())


def delete_conversation(
    db: Session,
    conversation_id: int,
    user_id: int,
) -> None:
    """删除会话；消息经 cascade 一并删除。"""
    conversation = get_conversation_for_user(db, conversation_id, user_id)
    if conversation is None:
        raise ValueError("会话不存在或无权访问")
    db.delete(conversation)
    db.commit()


def rename_conversation(
    db: Session,
    conversation_id: int,
    user_id: int,
    title: str,
) -> Conversation:
    conversation = get_conversation_for_user(db, conversation_id, user_id)
    if conversation is None:
        raise ValueError("会话不存在或无权访问")
    conversation.title = (title or "新对话").strip()[:200] or "新对话"
    conversation.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(conversation)
    return conversation
