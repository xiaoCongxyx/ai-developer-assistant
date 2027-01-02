# 通过环境变量管理敏感配置，并使用配置层统一加载，避免将 API Key 等敏感信息硬编码到业务代码中。
from pydantic import model_validator
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    llm_api_key: str
    llm_base_url: str
    llm_model: str

    embedding_model: str

    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    # False=HTTP（与只映射 6333 的 Compose 一致）；True=gRPC（需开放 6334）
    QDRANT_PREFER_GRPC: bool = False

    # Qdrant Collection 名称统一由配置层管理。
    #
    # 业务代码不直接硬编码 "document_chunks"，
    # 后续可以通过环境变量切换不同环境的 Collection。
    QDRANT_COLLECTION_NAME: str = "document_chunks"

    # JWT 签名密钥与过期时间。SECRET_KEY 必须来自环境变量，不要写死进仓库。
    SECRET_KEY: str
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # 默认本地 SQLite；上 Postgres 时只改环境变量即可。
    DATABASE_URL: str = "sqlite:///./ai_developer_assistant.db"

    # 默认本机 Redis；未启用时业务仍可先不依赖它。
    REDIS_URL: str = "redis://localhost:6379/0"

    # 登录失败限流：窗口内超过次数返回 429。
    LOGIN_FAIL_LIMIT: int = 5
    LOGIN_FAIL_WINDOW_SECONDS: int = 60

    # 聊天限流：每用户在窗口内最多 CHAT_RATE_LIMIT 次（含 stream）
    CHAT_RATE_LIMIT: int = 30
    CHAT_RATE_WINDOW_SECONDS: int = 60

    # 拼 prompt 时最多带入的历史条数；0 表示不截断。落库历史不受影响。
    CHAT_HISTORY_MAX_MESSAGES: int = 20
    # 自上次摘要后 history 又增加超过该条数则失效重算（避免摘要过旧）
    CHAT_HISTORY_SUMMARY_REFRESH_EVERY: int = 10

    # RAG：相对分数阈值 = 最高分 * 该比例；只保留够接近 top1 的片段
    RETRIEVAL_RELATIVE_SCORE_RATIO: float = 0.85
    # 同一文档最多保留几条高分 Chunk，避免结果被单文档占满
    RETRIEVAL_MAX_CHUNKS_PER_DOCUMENT: int = 2
    # RAG 最终返回的最大条数（Top-K）；向量检索会先多取候选再过滤
    RETRIEVAL_TOP_K: int = 5
    # 入库切分：块大小与重叠；改后需重跑文档任务才作用于旧数据
    CHUNK_SIZE: int = 500
    CHUNK_OVERLAP: int = 100

    # 访问日志：超过该毫秒打 warning，便于按级别筛慢接口
    ACCESS_LOG_SLOW_REQUEST_MS: float = 3000.0

    # Agent/Chat：单个工具调用的超时秒数（asyncio.wait_for）
    TOOL_CALL_TIMEOUT_SECONDS: float = 15.0
    # 单个工具失败后最多再试几次；0=不重试（总共只跑 1 次）
    TOOL_CALL_MAX_RETRIES: int = 1
    # Agent 主循环最多跑几轮工具调用（防无限循环）
    AGENT_MAX_TOOL_STEPS: int = 3
    # 需要检索时，最多允许几次 search_knowledge_base（含强制首检）
    AGENT_MAX_SEARCH_STEPS: int = 2

    # 文档处理任务队列 / 死信队列 key
    DOCUMENT_JOB_QUEUE_KEY: str = "document:jobs"
    DOCUMENT_JOB_DEAD_LETTER_KEY: str = "document:jobs:dead"

    # document-worker 心跳：前缀 + 实例 ID；定期 SET，过期则该实例不在线
    DOCUMENT_WORKER_HEARTBEAT_KEY: str = "document:worker:heartbeat"
    DOCUMENT_WORKER_HEARTBEAT_TTL_SECONDS: int = 30
    # 空则用 hostname（Compose 里通常是容器 ID）；本机多进程可手动区分
    DOCUMENT_WORKER_ID: str = ""

    # 逗号分隔的 CORS 白名单；换环境只改环境变量，不改 main.py。
    CORS_ORIGINS: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:8080,http://127.0.0.1:8080"
    )

    @property
    def cors_origin_list(self) -> list[str]:
        # 把 "a, b, c" 收成 ["a", "b", "c"]；空段丢掉。
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @model_validator(mode="after")
    def validate_chunk_params(self):
        # 启动期校验：切分关系 + 限流正数，避免坏 .env 拖到运行时才爆
        if self.CHUNK_SIZE <= 0:
            raise ValueError("CHUNK_SIZE 必须大于 0")
        if self.CHUNK_OVERLAP < 0:
            raise ValueError("CHUNK_OVERLAP 不能小于 0")
        if self.CHUNK_OVERLAP >= self.CHUNK_SIZE:
            raise ValueError("CHUNK_OVERLAP 必须小于 CHUNK_SIZE")
        if self.LOGIN_FAIL_LIMIT <= 0:
            raise ValueError("LOGIN_FAIL_LIMIT 必须大于 0")
        if self.LOGIN_FAIL_WINDOW_SECONDS <= 0:
            raise ValueError("LOGIN_FAIL_WINDOW_SECONDS 必须大于 0")
        if self.CHAT_RATE_LIMIT <= 0:
            raise ValueError("CHAT_RATE_LIMIT 必须大于 0")
        if self.CHAT_RATE_WINDOW_SECONDS <= 0:
            raise ValueError("CHAT_RATE_WINDOW_SECONDS 必须大于 0")
        if self.TOOL_CALL_TIMEOUT_SECONDS <= 0:
            raise ValueError("TOOL_CALL_TIMEOUT_SECONDS 必须大于 0")
        if self.TOOL_CALL_MAX_RETRIES < 0:
            raise ValueError("TOOL_CALL_MAX_RETRIES 不能小于 0")
        if self.AGENT_MAX_TOOL_STEPS <= 0:
            raise ValueError("AGENT_MAX_TOOL_STEPS 必须大于 0")
        if self.AGENT_MAX_SEARCH_STEPS <= 0:
            raise ValueError("AGENT_MAX_SEARCH_STEPS 必须大于 0")
        return self

    class Config:
        env_file = ".env"

settings = Settings()