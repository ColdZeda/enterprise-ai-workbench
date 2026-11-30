"""销售订单：`so_order` + `so_order_item` + 单号序列。

三点说明：

1. 单号沿用 plan §3.3 的规矩：**PG 序列**，不用 `COUNT(*)+1`，全局递增不按天重置。
2. `so_order_item` 对 `(order_id, item_id)` 唯一——同一物料在单里只能有一行，
   两行同物料会让"出库后库存是不是对得上"变成一道谜题。
3. `inv_movement` 已有的 `UNIQUE(ref_type, ref_item_id, type)` 就是防重复出库的闸：
   同一张订单明细不可能写两条 `type='out'` 的流水，服务层写错也进不去。

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE IF NOT EXISTS seq_so_order_no START WITH 1")

    op.create_table(
        "so_order",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("no", sa.String(length=32), nullable=False),
        sa.Column("customer_id", sa.BigInteger(), nullable=False),
        sa.Column("customer_name", sa.String(length=128), nullable=False),
        sa.Column("total_amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("owner_user_id", sa.BigInteger(), nullable=False),
        sa.Column("dept_id", sa.BigInteger(), nullable=True),
        sa.Column("delivery_date", sa.Date(), nullable=True),
        sa.Column("shipped_at", sa.DateTime(timezone=True), nullable=True),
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
            "status IN ('draft', 'confirmed', 'shipped', 'cancelled')",
            name=op.f("ck_so_order_status_valid"),
        ),
        sa.CheckConstraint("total_amount >= 0", name=op.f("ck_so_order_total_not_negative")),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["crm_customer.id"],
            name=op.f("fk_so_order_customer_id_crm_customer"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_so_order")),
        sa.UniqueConstraint("enterprise_id", "no", name="uq_so_order_enterprise_no"),
    )
    op.create_index("ix_so_order_ent_status", "so_order", ["enterprise_id", "status"], unique=False)
    op.create_index(op.f("ix_so_order_enterprise_id"), "so_order", ["enterprise_id"], unique=False)

    op.create_table(
        "so_order_item",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("order_id", sa.BigInteger(), nullable=False),
        sa.Column("item_id", sa.BigInteger(), nullable=False),
        sa.Column("item_name", sa.String(length=128), nullable=False),
        sa.Column("qty", sa.Numeric(precision=18, scale=3), nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("enterprise_id", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint("qty > 0", name=op.f("ck_so_order_item_qty_positive")),
        sa.CheckConstraint("unit_price >= 0", name=op.f("ck_so_order_item_price_not_negative")),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["md_item.id"],
            name=op.f("fk_so_order_item_item_id_md_item"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["so_order.id"],
            name=op.f("fk_so_order_item_order_id_so_order"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_so_order_item")),
        sa.UniqueConstraint("order_id", "item_id", name="uq_so_order_item_order_item"),
    )
    op.create_index(
        op.f("ix_so_order_item_enterprise_id"), "so_order_item", ["enterprise_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_so_order_item_enterprise_id"), table_name="so_order_item")
    op.drop_table("so_order_item")
    op.drop_index(op.f("ix_so_order_enterprise_id"), table_name="so_order")
    op.drop_index("ix_so_order_ent_status", table_name="so_order")
    op.drop_table("so_order")
    op.execute("DROP SEQUENCE IF EXISTS seq_so_order_no")
