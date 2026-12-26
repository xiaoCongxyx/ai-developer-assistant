"""initial schema

Revision ID: 5023da0f9ead
Revises:
Create Date: 2026-12-19 15:29:08.424693

基线 revision：当前 Postgres 已由 create_all 建好表，且与 Model 一致，
故 autogenerate 无 DDL（upgrade/downgrade 为 pass）。
下一步对已有库执行 alembic stamp head，把版本指针钉在本 revision，
之后改 Model 再 autogenerate 才会产出真正的 ALTER/CREATE。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "5023da0f9ead"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # 基线：库表已存在且与 metadata 一致，无需 CREATE。
    pass


def downgrade() -> None:
    """Downgrade schema."""
    # 基线无 DDL 可回滚；勿在此处 drop 业务表。
    pass
