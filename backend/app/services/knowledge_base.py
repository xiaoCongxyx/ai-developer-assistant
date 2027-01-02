from sqlalchemy import null, select
from sqlalchemy.orm import Session

from app.schemas.knowledge_base import KnowledgeBaseCreate, KnowledgeBaseUpdate
from app.models.knowledge_base import KnowledgeBase


def create_knowledge_base(
    db: Session,
    data: KnowledgeBaseCreate,
    user_id: int,
) -> KnowledgeBase:
    """
    创建知识库，并记下当前用户。

    user_id 由接口从 JWT 传入，不从前端 body 读取。
    列表现在仍返回全部知识库，按用户过滤放到下一步。
    """
    if user_id <= 0:
        raise ValueError("user_id 必须是正整数")

    knowledge_base = KnowledgeBase(
        name=data.name,
        description=data.description,
        user_id=user_id,
    )

    db.add(knowledge_base)
    db.commit()
    db.refresh(knowledge_base)

    return knowledge_base

def get_knowledge_bases(db: Session, user_id: int) -> list[KnowledgeBase]:
    """
    只返回当前用户的知识库。

    登录只能证明身份。列表必须再按主人过滤，
    否则任意登录用户都能看到别人的库。
    详情、上传、检索的越权检查放到下一步。
    """
    if user_id <= 0:
        raise ValueError("user_id 必须是正整数")

    result = db.execute(
        select(KnowledgeBase)
        .where(KnowledgeBase.user_id == user_id)
        .order_by(KnowledgeBase.created_at.desc())
    )

    return list(result.scalars().all())
  
def get_knowledge_base(db: Session, knowledge_base_id: int) -> KnowledgeBase | None:
    """
    根据 id 查询 knowledge
    """

    result = db.execute(
        select(KnowledgeBase).where(
            KnowledgeBase.id == knowledge_base_id
        )
    )

    return result.scalar_one_or_none()

def get_knowledge_base_for_user(
    db: Session,
    knowledge_base_id: int,
    user_id: int,
) -> KnowledgeBase | None:
    """
    按 id 读取知识库，并且必须属于当前用户。

    别人的库和不存在的库都返回 None，
    接口统一映射成 404，避免暴露这个 id 是否存在。
    """
    if knowledge_base_id <= 0 or user_id <= 0:
        raise ValueError("id 必须是正整数")

    result = db.execute(
        select(KnowledgeBase).where(
            KnowledgeBase.id == knowledge_base_id,
            KnowledgeBase.user_id == user_id,
        )
    )

    return result.scalar_one_or_none()

def update_knowledge_base(db: Session, knowledge_base: KnowledgeBase, data: KnowledgeBaseUpdate) -> KnowledgeBase:
    """
    更新 knowledge
    """

    knowledge_base.name = data.name
    knowledge_base.description = data.description

    db.commit()
    db.refresh(knowledge_base)

    return knowledge_base

def delete__knowledge_base(db: Session, knowledge_base: KnowledgeBase):
    """
    删除 knowledge
    """

    db.delete(knowledge_base)
    db.commit()