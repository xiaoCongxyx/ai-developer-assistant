"""
统一导入 SQLAlchemy ORM 模型。

确保应用启动或测试运行时，所有模型都能被正确注册，
避免 relationship() 无法解析关联模型。
"""

from app.models.knowledge_base import KnowledgeBase
from app.models.document import Document
from app.models.document_content import DocumentContent
from app.models.document_chunk import DocumentChunk
from app.models.prompt import Prompt
from app.models.user import User
from app.models.conversation import Conversation, Message

__all__ = [
    "KnowledgeBase",
    "Document",
    "DocumentContent",
    "DocumentChunk",
    "Prompt",
    "User",
    "Conversation",
    "Message",
]