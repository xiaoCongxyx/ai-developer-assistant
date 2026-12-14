from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    """
    存活检查。

    只证明 API 进程能响应。
    不检查模型、Qdrant 或数据库，那些留给就绪检查。
    """
    return {
        "success": True,
        "status": "ok",
    }
