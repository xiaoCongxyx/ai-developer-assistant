"""add conversation summary

Revision ID: a1b2c3d4e5f6
Revises: faf6008f3a49
Create Date: 2026-12-19 17:41:00.000000

会话可空 summary：缓存被截断早期历史的滚动摘要，避免每轮重算。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "faf6008f3a49"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("conversations", sa.Column("summary", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("conversations", "summary")
