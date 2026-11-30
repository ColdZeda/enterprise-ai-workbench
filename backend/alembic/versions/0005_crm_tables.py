"""CRM：客户、跟进、销售日报。

手工写的，没用 autogenerate（三张表结构简单，字段取舍在 `plan-changes.md` D-013 里）。
两条不显然的地方：

1. `crm_customer` 的 CHECK `is_public OR owner_user_id IS NOT NULL`——公海客户不能有归属，
   私海客户必须有归属。这条约束让"既在公海又有归属"的脏数据插不进来。
2. 没有物理删除，也没有 `deleted_at`：不要的客户走 `is_public=true` 进公海，
   跟进记录跟着客户走，不会断链。

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "crm_customer",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("customer_name", sa.String(length=128), nullable=False),
        sa.Column("company_name", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("tags", sa.String(length=512), nullable=True),
        sa.Column("grade", sa.String(length=16), server_default="C", nullable=False),
        sa.Column("owner_user_id", sa.BigInteger(), nullable=True),
        sa.Column("dept_id", sa.BigInteger(), nullable=True),
        sa.Column("is_public", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("contact_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_follow_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_follow_time", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint("grade IN ('A', 'B', 'C', 'D')", name=op.f("ck_crm_customer_grade_valid")),
        sa.CheckConstraint(
            "is_public OR owner_user_id IS NOT NULL", name=op.f("ck_crm_customer_owner_required")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_crm_customer")),
    )
    op.create_index(
        "ix_crm_customer_ent_public", "crm_customer", ["enterprise_id", "is_public"], unique=False
    )
    op.create_index(
        "ix_crm_customer_ent_owner",
        "crm_customer",
        ["enterprise_id", "owner_user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_crm_customer_enterprise_id"), "crm_customer", ["enterprise_id"], unique=False
    )

    op.create_table(
        "crm_follow",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("customer_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("follow_type", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("next_follow_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("enterprise_id", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint(
            "follow_type IN ('phone', 'wechat', 'visit', 'other')",
            name=op.f("ck_crm_follow_type_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["crm_customer.id"],
            name=op.f("fk_crm_follow_customer_id_crm_customer"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_crm_follow")),
    )
    op.create_index(
        "ix_crm_follow_customer", "crm_follow", ["customer_id", "created_at"], unique=False
    )
    op.create_index(
        op.f("ix_crm_follow_enterprise_id"), "crm_follow", ["enterprise_id"], unique=False
    )

    op.create_table(
        "crm_daily_report",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("report_date", sa.Date(), nullable=False),
        sa.Column("call_cnt", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("wechat_add_cnt", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("intention_cust_cnt", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("visit_cnt", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("experience", sa.Text(), nullable=True),
        sa.Column("tomorrow_plan", sa.Text(), nullable=True),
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
            "call_cnt >= 0 AND wechat_add_cnt >= 0 "
            "AND intention_cust_cnt >= 0 AND visit_cnt >= 0",
            name=op.f("ck_crm_daily_report_counts_not_negative"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_crm_daily_report")),
        sa.UniqueConstraint(
            "enterprise_id", "user_id", "report_date", name="uq_crm_daily_user_date"
        ),
    )
    op.create_index(
        op.f("ix_crm_daily_report_enterprise_id"),
        "crm_daily_report",
        ["enterprise_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_crm_daily_report_enterprise_id"), table_name="crm_daily_report"
    )
    op.drop_table("crm_daily_report")
    op.drop_index(op.f("ix_crm_follow_enterprise_id"), table_name="crm_follow")
    op.drop_index("ix_crm_follow_customer", table_name="crm_follow")
    op.drop_table("crm_follow")
    op.drop_index(op.f("ix_crm_customer_enterprise_id"), table_name="crm_customer")
    op.drop_index("ix_crm_customer_ent_owner", table_name="crm_customer")
    op.drop_index("ix_crm_customer_ent_public", table_name="crm_customer")
    op.drop_table("crm_customer")
