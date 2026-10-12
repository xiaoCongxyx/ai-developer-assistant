# 通过环境变量管理敏感配置，并使用配置层统一加载，避免将 API Key 等敏感信息硬编码到业务代码中。
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    llm_api_key: str
    llm_base_url: str
    llm_model: str

    embedding_model: str

    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333

    # Qdrant Collection 名称统一由配置层管理。
    #
    # 业务代码不直接硬编码 "document_chunks"，
    # 后续可以通过环境变量切换不同环境的 Collection。
    QDRANT_COLLECTION_NAME: str = "document_chunks"

    class Config:
        env_file = ".env"

settings = Settings()