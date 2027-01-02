"""add knowledge base user_id

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-30 15:00:00.000000

知识库可空 user_id：旧数据还没有主人，接口按用户过滤放到下一步。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "knowledge_bases",
        sa.Column("user_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_knowledge_bases_user_id_users",
        "knowledge_bases",
        "users",
        ["user_id"],
        ["id"],
    )
    op.create_index(
        "ix_knowledge_bases_user_id",
        "knowledge_bases",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_knowledge_bases_user_id", table_name="knowledge_bases")
    op.drop_constraint(
        "fk_knowledge_bases_user_id_users",
        "knowledge_bases",
        type_="foreignkey",
    )
    op.drop_column("knowledge_bases", "user_id")
