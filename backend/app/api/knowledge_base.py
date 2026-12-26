from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.knowledge_base import KnowledgeBaseCreate, KnowledgeBaseResponse, KnowledgeBaseUpdate
from app.services.knowledge_base import create_knowledge_base, delete__knowledge_base, get_knowledge_base, get_knowledge_bases, update_knowledge_base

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
    _user: User = Depends(get_current_user),
):
    """
    创建 knowledgeBase。

    写操作需要登录，避免匿名改数据。
    """

    return create_knowledge_base(db, data)

@router.get(
    "",
    response_model=list[KnowledgeBaseResponse],
)
def get_knowledge_bases_api(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """
    获取所有 knowledgeBase。

    读接口同样需要登录，与整站登录态对齐。
    """

    return get_knowledge_bases(db)

@router.get(
    "/{knowledge_base_id}",
    response_model=KnowledgeBaseResponse,
)
def get_knowledge_base_api(
    knowledge_base_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """
    根据 id 获取 knowledgeBase。读接口需要登录。
    """

    knowledge_base = get_knowledge_base(db, knowledge_base_id)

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
    _user: User = Depends(get_current_user),
):
    """
    更新 knowledgeBase。写操作需要登录。
    """

    knowledge_base = get_knowledge_base(db, knowledge_base_id)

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
    _user: User = Depends(get_current_user),
):
    """
    删除指定 knowledgeBase。写操作需要登录。
    """

    knowledge_base = get_knowledge_base(
        db,
        knowledge_base_id,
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
