"""基线迁移：启用 pgvector。

为什么单独一个迁移：扩展是后续所有向量列（`kb_chunk.embedding`）的前置条件，
把它和建表混在一起，回滚时就分不清"删扩展"和"删表"谁先谁后。

Revision ID: 0001
Revises:
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")


def downgrade() -> None:
    # 只有在没有向量列依赖时才能执行；若已有依赖，PG 会拒绝并报错，这是期望行为
    op.execute("DROP EXTENSION IF EXISTS vector")
