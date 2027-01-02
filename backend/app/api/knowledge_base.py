from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.knowledge_base import KnowledgeBaseCreate, KnowledgeBaseResponse, KnowledgeBaseUpdate
from app.services.knowledge_base import create_knowledge_base, delete__knowledge_base, get_knowledge_base_for_user, get_knowledge_bases, update_knowledge_base

router = APIRouter(
    prefix="/knowledge-bases",
    tags=["Knowledge Base"]
)

@router.post(
    "",
    response_model=KnowledgeBaseResponse,
)
def create_knowledge_base_api(
    data: KnowledgeBaseCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    创建知识库。主人取当前登录用户，不取请求体。
    """
    return create_knowledge_base(db, data, user_id=user.id)

@router.get(
    "",
    response_model=list[KnowledgeBaseResponse],
)
def get_knowledge_bases_api(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    只返回当前登录用户自己的知识库。
    """
    return get_knowledge_bases(db, user_id=user.id)

@router.get(
    "/{knowledge_base_id}",
    response_model=KnowledgeBaseResponse,
)
def get_knowledge_base_api(
    knowledge_base_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    按 id 读取当前用户自己的知识库。
    不是自己的，或不存在，都返回 404。
    """
    knowledge_base = get_knowledge_base_for_user(
        db,
        knowledge_base_id,
        user_id=user.id,
    )

    if knowledge_base is None:
        raise HTTPException(
            status_code=404,
            detail="知识库不存在",
        )

    return knowledge_base

@router.put(
    "/{knowledge_base_id}",
    response_model=KnowledgeBaseResponse,
)
def update_knowledge_base_api(
    knowledge_base_id: int,
    data: KnowledgeBaseUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    只允许更新当前用户自己的知识库。
    不是自己的，或不存在，都返回 404。
    """
    knowledge_base = get_knowledge_base_for_user(
        db,
        knowledge_base_id,
        user_id=user.id,
    )

    if knowledge_base is None:
        raise HTTPException(
            status_code=404,
            detail="知识库不存在",
        )

    return update_knowledge_base(db, knowledge_base, data)

@router.delete("/{knowledge_base_id}")
def delete_knowledge_base_api(
    knowledge_base_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    只允许删除当前用户自己的知识库。
    不是自己的，或不存在，都返回 404。
    """
    knowledge_base = get_knowledge_base_for_user(
        db,
        knowledge_base_id,
        user_id=user.id,
    )

    if knowledge_base is None:
        raise HTTPException(
            status_code=404,
            detail="知识库不存在",
        )

    delete__knowledge_base(db, knowledge_base)

    return {
        "message": "知识库删除成功",
    }
