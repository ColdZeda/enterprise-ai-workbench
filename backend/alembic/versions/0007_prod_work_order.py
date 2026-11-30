"""生产工单：`prod_work_order` + 单号序列。

两点说明：

1. 状态用英文枚举 + CHECK，不抄参照的 `'待排产'` 中文默认值（同 D-014.1）。
2. `finish_num` 是**实际入库量**，`CHECK (finish_num <= produce_num)`：
   计划 100 实际只产出 98 是真实情况，不该被约束挡掉，但也不能超产。

完工入库的幂等不靠这里，靠 `inv_movement` 现成的 `UNIQUE(ref_type, ref_item_id, type)`。

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE IF NOT EXISTS seq_prod_work_order_no START WITH 1")

    op.create_table(
        "prod_work_order",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("no", sa.String(length=32), nullable=False),
        sa.Column("order_id", sa.BigInteger(), nullable=True),
        sa.Column("item_id", sa.BigInteger(), nullable=False),
        sa.Column("item_name", sa.String(length=128), nullable=False),
        sa.Column("produce_num", sa.Numeric(precision=18, scale=3), nullable=False),
        sa.Column("finish_num", sa.Numeric(precision=18, scale=3), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("plan_finish_date", sa.Date(), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("owner_user_id", sa.BigInteger(), nullable=False),
        sa.Column("dept_id", sa.BigInteger(), nullable=True),
        sa.Column("remark", sa.Text(), nullable=True),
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
        sa.Column("enterprise_id", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'in_progress', 'done', 'cancelled')",
            name=op.f("ck_prod_work_order_status_valid"),
        ),
        sa.CheckConstraint("produce_num > 0", name=op.f("ck_prod_work_order_produce_positive")),
        sa.CheckConstraint(
            "finish_num >= 0 AND finish_num <= produce_num",
            name=op.f("ck_prod_work_order_finish_within_plan"),
        ),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["md_item.id"],
            name=op.f("fk_prod_work_order_item_id_md_item"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["so_order.id"],
            name=op.f("fk_prod_work_order_order_id_so_order"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_prod_work_order")),
        sa.UniqueConstraint("enterprise_id", "no", name="uq_prod_work_order_enterprise_no"),
    )
    op.create_index(
        "ix_prod_work_order_ent_status",
        "prod_work_order",
        ["enterprise_id", "status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_prod_work_order_enterprise_id"),
        "prod_work_order",
        ["enterprise_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_prod_work_order_enterprise_id"), table_name="prod_work_order")
    op.drop_index("ix_prod_work_order_ent_status", table_name="prod_work_order")
    op.drop_table("prod_work_order")
    op.execute("DROP SEQUENCE IF EXISTS seq_prod_work_order_no")
