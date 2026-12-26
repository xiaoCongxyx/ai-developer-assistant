from pydantic import BaseModel, Field
from typing import Literal

from app.schemas.retrieval import RetrievedChunk

class ChatMessage(BaseModel):
    role: Literal['user', 'assistant']
    content: str
class ChatRequest(BaseModel):
    message: str = Field(..., description="用户问题")
    history: list[ChatMessage] = Field(
        default_factory=list,
        description="历史对话消息"
    )
    knowledge_base_id: int | None = None
    conversation_id: int | None = Field(
        default=None,
        description="可选；传入则把本轮 user/assistant 写入该会话",
    )

class ChatResponse(BaseModel):
    success: bool
    content: str
    references: list[RetrievedChunk] = []    # 新增：引用来源