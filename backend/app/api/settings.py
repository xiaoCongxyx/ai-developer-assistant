from fastapi import APIRouter

from app.core.config import settings

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/public")
def get_public_settings():
    """
    返回可给前端看的运行配置。

    不包含 API Key。设置页先做只读展示，不在这里改 .env。
    限流 / 历史窗口也下发：前端可对齐展示，避免只写死本地常量。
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
            # true=gRPC（需 6334）；false=HTTP（与默认 Compose 一致）
            "qdrant_prefer_grpc": settings.QDRANT_PREFER_GRPC,
            # 非敏感运行参数：聊天保护与上下文窗口策略
            "chat_rate_limit": settings.CHAT_RATE_LIMIT,
            "chat_rate_window_seconds": settings.CHAT_RATE_WINDOW_SECONDS,
            # 登录失败限流：非敏感，便于核对防爆破策略
            "login_fail_limit": settings.LOGIN_FAIL_LIMIT,
            "login_fail_window_seconds": settings.LOGIN_FAIL_WINDOW_SECONDS,
            "chat_history_max_messages": settings.CHAT_HISTORY_MAX_MESSAGES,
            "chat_history_summary_refresh_every": settings.CHAT_HISTORY_SUMMARY_REFRESH_EVERY,
            # RAG 相对阈值：非敏感，便于设置页核对当前召回策略
            "retrieval_relative_score_ratio": settings.RETRIEVAL_RELATIVE_SCORE_RATIO,
            # 文档级去重上限：非敏感，便于核对召回多样性策略
            "retrieval_max_chunks_per_document": settings.RETRIEVAL_MAX_CHUNKS_PER_DOCUMENT,
            # 向量检索 Top-K：非敏感，便于核对先取多少条再过滤
            "retrieval_top_k": settings.RETRIEVAL_TOP_K,
            # 入库切分：非敏感；改后需重跑文档任务才作用于旧向量
            "chunk_size": settings.CHUNK_SIZE,
            "chunk_overlap": settings.CHUNK_OVERLAP,
            # 访问日志慢请求阈值（毫秒）：非敏感，便于核对 warning 门槛
            "access_log_slow_request_ms": settings.ACCESS_LOG_SLOW_REQUEST_MS,
            # Agent 单工具超时（秒）：非敏感，便于核对 wait_for 阈值
            "tool_call_timeout_seconds": settings.TOOL_CALL_TIMEOUT_SECONDS,
            # 失败后再试次数；0=不重试（总共只跑 1 次）
            "tool_call_max_retries": settings.TOOL_CALL_MAX_RETRIES,
            "agent_max_tool_steps": settings.AGENT_MAX_TOOL_STEPS,
            "agent_max_search_steps": settings.AGENT_MAX_SEARCH_STEPS,
        },
    }
