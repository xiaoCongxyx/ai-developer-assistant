"""
会话业务层：创建与按用户列表。

强制 user_id 过滤，避免只靠前端藏 ID。HTTP 路由下一步再接。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation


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
