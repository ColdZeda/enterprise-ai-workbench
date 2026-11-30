"""合伙人四表：分权 / 分利规则 / 业绩台账 / 结算流水。

两处关键约束：

1. `partner_config` 的 `(企业, 用户)` 唯一——一个员工只有一条分权配置。
2. `partner_settle_flow` 用**两个部分唯一索引**做幂等：
   `(企业, 模式, order_id) WHERE order_id IS NOT NULL` 与
   `(企业, 模式, performance_id) WHERE performance_id IS NOT NULL`。
   参照只靠"先查一次再插"，并发下会双写；索引是最后一道闸。

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "partner_config",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("partner_type", sa.String(length=32), nullable=False),
        sa.Column("data_scope", sa.SmallInteger(), nullable=False),
        sa.Column("menu_codes", sa.Text(), nullable=False),
        sa.Column("default_ratio", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("enable", sa.SmallInteger(), nullable=False),
        sa.Column("remark", sa.String(length=512), nullable=True),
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
            "default_ratio >= 0 AND default_ratio <= 100",
            name=op.f("ck_partner_config_ratio_in_range"),
        ),
        sa.CheckConstraint(
            "data_scope IN (1, 2, 3)", name=op.f("ck_partner_config_data_scope_valid")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["sys_user.id"],
            name=op.f("fk_partner_config_user_id_sys_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_partner_config")),
        sa.UniqueConstraint("enterprise_id", "user_id", name="uq_partner_config_enterprise_user"),
    )
    op.create_index(
        op.f("ix_partner_config_enterprise_id"), "partner_config", ["enterprise_id"], unique=False
    )

    op.create_table(
        "partner_settle_rule",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("settle_type", sa.String(length=16), nullable=False),
        sa.Column("ratio", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("settle_condition", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("enable", sa.SmallInteger(), nullable=False),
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
            "settle_type IN ('order', 'performance')",
            name=op.f("ck_partner_settle_rule_settle_type_valid"),
        ),
        sa.CheckConstraint(
            "ratio >= 0 AND ratio <= 100", name=op.f("ck_partner_settle_rule_ratio_in_range")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["sys_user.id"],
            name=op.f("fk_partner_settle_rule_user_id_sys_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_partner_settle_rule")),
        sa.UniqueConstraint(
            "enterprise_id",
            "user_id",
            "settle_type",
            name="uq_partner_rule_enterprise_user_type",
        ),
    )
    op.create_index(
        op.f("ix_partner_settle_rule_enterprise_id"),
        "partner_settle_rule",
        ["enterprise_id"],
        unique=False,
    )

    op.create_table(
        "partner_performance",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("order_id", sa.BigInteger(), nullable=True),
        sa.Column("order_no", sa.String(length=32), nullable=True),
        sa.Column("performance_amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("ratio", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("estimate_amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("period", sa.String(length=7), nullable=False),
        sa.Column("remark", sa.String(length=512), nullable=True),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("enterprise_id", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint(
            "performance_amount > 0", name=op.f("ck_partner_performance_amount_positive")
        ),
        sa.CheckConstraint(
            "ratio >= 0 AND ratio <= 100", name=op.f("ck_partner_performance_ratio_in_range")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["sys_user.id"],
            name=op.f("fk_partner_performance_user_id_sys_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_partner_performance")),
    )
    op.create_index(
        "ix_partner_performance_ent_user",
        "partner_performance",
        ["enterprise_id", "user_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_performance_period", "partner_performance", ["period"], unique=False
    )
    op.create_index(
        op.f("ix_partner_performance_enterprise_id"),
        "partner_performance",
        ["enterprise_id"],
        unique=False,
    )

    op.create_table(
        "partner_settle_flow",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("settle_type", sa.String(length=16), nullable=False),
        sa.Column("order_id", sa.BigInteger(), nullable=True),
        sa.Column("performance_id", sa.BigInteger(), nullable=True),
        sa.Column("base_amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("ratio", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("settle_amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("settle_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("remark", sa.String(length=512), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("enterprise_id", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint(
            "settle_type IN ('order', 'performance')",
            name=op.f("ck_partner_settle_flow_settle_type_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'settled', 'cancelled')",
            name=op.f("ck_partner_settle_flow_status_valid"),
        ),
        sa.CheckConstraint(
            "base_amount >= 0", name=op.f("ck_partner_settle_flow_base_not_negative")
        ),
        sa.CheckConstraint(
            "settle_amount >= 0", name=op.f("ck_partner_settle_flow_settle_not_negative")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["sys_user.id"],
            name=op.f("fk_partner_settle_flow_user_id_sys_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_partner_settle_flow")),
    )
    op.create_index(
        "uq_partner_flow_order",
        "partner_settle_flow",
        ["enterprise_id", "settle_type", "order_id"],
        unique=True,
        postgresql_where=sa.text("order_id IS NOT NULL"),
    )
    op.create_index(
        "uq_partner_flow_performance",
        "partner_settle_flow",
        ["enterprise_id", "settle_type", "performance_id"],
        unique=True,
        postgresql_where=sa.text("performance_id IS NOT NULL"),
    )
    op.create_index(
        "ix_partner_flow_ent_user",
        "partner_settle_flow",
        ["enterprise_id", "user_id"],
        unique=False,
    )
    op.create_index(
        "ix_partner_flow_ent_status",
        "partner_settle_flow",
        ["enterprise_id", "status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_partner_settle_flow_enterprise_id"),
        "partner_settle_flow",
        ["enterprise_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_partner_settle_flow_enterprise_id"), table_name="partner_settle_flow")
    op.drop_index("ix_partner_flow_ent_status", table_name="partner_settle_flow")
    op.drop_index("ix_partner_flow_ent_user", table_name="partner_settle_flow")
    op.drop_index(
        "uq_partner_flow_performance",
        table_name="partner_settle_flow",
        postgresql_where=sa.text("performance_id IS NOT NULL"),
    )
    op.drop_index(
        "uq_partner_flow_order",
        table_name="partner_settle_flow",
        postgresql_where=sa.text("order_id IS NOT NULL"),
    )
    op.drop_table("partner_settle_flow")

    op.drop_index(op.f("ix_partner_performance_enterprise_id"), table_name="partner_performance")
    op.drop_index("ix_partner_performance_period", table_name="partner_performance")
    op.drop_index("ix_partner_performance_ent_user", table_name="partner_performance")
    op.drop_table("partner_performance")

    op.drop_index(op.f("ix_partner_settle_rule_enterprise_id"), table_name="partner_settle_rule")
    op.drop_table("partner_settle_rule")

    op.drop_index(op.f("ix_partner_config_enterprise_id"), table_name="partner_config")
    op.drop_table("partner_config")
