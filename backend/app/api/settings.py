from fastapi import APIRouter

from app.core.config import settings

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/public")
def get_public_settings():
    """
    返回可给前端看的运行配置。

    不包含 API Key。设置页先做只读展示，不在这里改 .env。
    """
    return {
        "success": True,
        "settings": {
            "llm_base_url": settings.llm_base_url,
            "llm_model": settings.llm_model,
            "embedding_model": settings.embedding_model,
            "qdrant_host": settings.QDRANT_HOST,
            "qdrant_port": settings.QDRANT_PORT,
            "qdrant_collection_name": settings.QDRANT_COLLECTION_NAME,
        },
    }
