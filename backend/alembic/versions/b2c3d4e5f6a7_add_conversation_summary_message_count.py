"""add conversation summary_message_count

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-19 17:45:00.000000

记录生成 summary 时的 history 条数，用于缓存失效。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column("summary_message_count", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("conversations", "summary_message_count")
