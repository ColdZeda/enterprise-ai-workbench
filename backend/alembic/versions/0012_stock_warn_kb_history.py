"""库存预警台账 + 知识库问答历史。

`inv_stock_warn` **不是规则表**：规则就是 `md_item.safety_stock × sys_config.stock.warn_ratio`，
再建一张规则表会让"到底哪个阈值算数"变成两个答案。这里存的是每次扫描的判定结果：
`status='open'` 时同一物料只允许一条（部分唯一索引），库存回到线上自动 `closed`。

`kb_chat_history` 只给本人看（`user_id` 进 WHERE），`hits` 存命中块的 id/标题/章节/分数，
不存原文——原文在 `kb_chunk` 里，按 id 回查。

**`kb_doc_version` 故意不建**：版本历史已经是 `kb_document` 的 `title + version` 行
（`/documents/{id}/versions` 与 `/restore` 在用）。再建一张就是同一事实两份存储，
回滚时还得同步两处——那正是"看起来有用、实际增加出错面"的表。

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "inv_stock_warn",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("enterprise_id", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.Column("item_id", sa.BigInteger(), nullable=False),
        sa.Column("item_code", sa.String(length=32), nullable=False),
        sa.Column("item_name", sa.String(length=128), nullable=False),
        sa.Column("stock_num", sa.Numeric(precision=18, scale=3), nullable=False),
        sa.Column("safety_stock", sa.Numeric(precision=18, scale=3), nullable=False),
        sa.Column("threshold", sa.Numeric(precision=18, scale=3), nullable=False),
        sa.Column("gap_qty", sa.Numeric(precision=18, scale=3), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('open', 'closed')", name=op.f("ck_inv_stock_warn_status_valid")
        ),
        sa.CheckConstraint(
            "level IN ('warn', 'critical')", name=op.f("ck_inv_stock_warn_level_valid")
        ),
        sa.CheckConstraint(
            "safety_stock >= 0 AND threshold >= 0",
            name=op.f("ck_inv_stock_warn_threshold_not_negative"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inv_stock_warn")),
    )
    op.create_index(
        "uq_inv_stock_warn_open_item",
        "inv_stock_warn",
        ["enterprise_id", "item_id"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
    )
    op.create_index(
        "ix_inv_stock_warn_ent_status", "inv_stock_warn", ["enterprise_id", "status"], unique=False
    )
    op.create_index(
        op.f("ix_inv_stock_warn_enterprise_id"), "inv_stock_warn", ["enterprise_id"], unique=False
    )

    op.create_table(
        "kb_chat_history",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("enterprise_id", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("rejected", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=True),
        sa.Column("threshold", sa.Float(), nullable=True),
        sa.Column(
            "hits",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("hit_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("provider", sa.String(length=16), nullable=True),
        sa.Column("fallback_reason", sa.String(length=64), nullable=True),
        sa.Column("cost_ms", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "rejected IN (true, false)", name=op.f("ck_kb_chat_history_rejected_bool")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_kb_chat_history")),
    )
    op.create_index(
        "ix_kb_chat_history_ent_user",
        "kb_chat_history",
        ["enterprise_id", "user_id", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_kb_chat_history_enterprise_id"),
        "kb_chat_history",
        ["enterprise_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_kb_chat_history_enterprise_id"), table_name="kb_chat_history")
    op.drop_index("ix_kb_chat_history_ent_user", table_name="kb_chat_history")
    op.drop_table("kb_chat_history")

    op.drop_index(op.f("ix_inv_stock_warn_enterprise_id"), table_name="inv_stock_warn")
    op.drop_index("ix_inv_stock_warn_ent_status", table_name="inv_stock_warn")
    op.drop_index("uq_inv_stock_warn_open_item", table_name="inv_stock_warn")
    op.drop_table("inv_stock_warn")
