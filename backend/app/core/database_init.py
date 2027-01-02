from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.core.database import engine, SessionLocal
from app.prompts.default import DEFAULT_SYSTEM_PROMPT
from app.models.prompt import Base,Prompt

# 当前：create_all 适合本地从零建表。
# 生产改表应走 Alembic migration（下一步引入），避免「只加列、不改已有库」的盲区。

# Python 执行 import 时，会执行 KnowledgeBase 类定义  于是它才会注册到 Base.metadata 才会创建 knowledge_bases 表
from app.models.knowledge_base import KnowledgeBase
from app.models.document import Document
from app.models.document_content import DocumentContent
from app.models.document_chunk import DocumentChunk
from app.models.user import User
from app.models.conversation import Conversation, Message  # noqa: F401

def init_database():
  """
  初始化数据库。

  1. 创建不存在的数据表
  2. 初始化默认 Prompt
  """

  # ⭐ 根据 Model 创建数据库表（仅补「尚不存在」的表；已有表结构变更不会自动同步）
  try:
    Base.metadata.create_all(bind=engine)
  except OperationalError as exc:
    # 启动期连不上库时堆栈很长；先给可执行的下一步。
    raise RuntimeError(
      "无法连接数据库。若使用 Compose Postgres，请先执行："
      "docker compose up -d postgres"
      "（并确认 backend/.env 的 DATABASE_URL 指向可达地址）。"
    ) from exc

  # 创建数据库 Session
  db = SessionLocal()

  try:
    # 查询是否已经存在默认 Prompt
    result = db.execute(
      select(Prompt).where(Prompt.is_default.is_(True))
    )

    default_prompt = result.scalar_one_or_none()

    # 如果不存在，则创建一个默认 Prompt
    if default_prompt is None:
      prompt = Prompt(
        name="默认助手",
        description="AI Developer Assistant 默认 Prompt",
        content=DEFAULT_SYSTEM_PROMPT,
        is_default=True,
      )

      db.add(prompt)
      db.commit()

  finally:
    # ⭐ 无论成功还是失败，都关闭数据库 Session
    db.close()