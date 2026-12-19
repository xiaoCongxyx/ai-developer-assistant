"""
Alembic 运行时入口：接到本项目的 DATABASE_URL 与 Base.metadata。

密码不写进 alembic.ini；从 settings 注入。
必须 import 各 Model，表才会出现在 metadata 里（与 database_init 同理）。
"""

from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context

from app.core.config import settings
from app.models.prompt import Base

# noqa: F401 — 仅为注册到 Base.metadata，供 autogenerate 对比
from app.models.knowledge_base import KnowledgeBase  # noqa: F401
from app.models.document import Document  # noqa: F401
from app.models.document_content import DocumentContent  # noqa: F401
from app.models.document_chunk import DocumentChunk  # noqa: F401
from app.models.user import User  # noqa: F401
from app.models.conversation import Conversation, Message  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# ConfigParser 把 % 当插值；URL 里的 % 要写成 %%
config.set_main_option(
    "sqlalchemy.url",
    settings.DATABASE_URL.replace("%", "%%"),
)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """离线模式：只生成 SQL，不实际连库。"""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """在线模式：连上数据库执行 migration。"""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
