"""系统配置与操作日志。

`sys_config` 的 `(enterprise_id, config_key)` 唯一：同一个键只能有一条，改错值好改，
改出两条就只能靠人记住哪条是真的。`value_type` 用 CHECK 卡死四种，
否则前端只能猜"这条是数字还是字符串"，猜错的表现是 `"false"` 被当成真。

`sys_oper_log` 不建外键（`user_id` 允许为 0 表示未认证请求），也没有 `updated_at`：
日志只写不改。

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sys_config",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("config_key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("config_value", sa.Text(), nullable=False),
        sa.Column("value_type", sa.String(length=8), nullable=False),
        sa.Column("group_code", sa.String(length=16), nullable=False),
        sa.Column("remark", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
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
            "value_type IN ('str', 'int', 'bool', 'decimal')",
            name=op.f("ck_sys_config_value_type_valid"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sys_config")),
        sa.UniqueConstraint("enterprise_id", "config_key", name="uq_sys_config_ent_key"),
    )
    op.create_index(
        "ix_sys_config_ent_group", "sys_config", ["enterprise_id", "group_code"], unique=False
    )
    op.create_index(
        op.f("ix_sys_config_enterprise_id"), "sys_config", ["enterprise_id"], unique=False
    )

    op.create_table(
        "sys_oper_log",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("enterprise_id", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.Column("trace_id", sa.String(length=32), nullable=True),
        sa.Column("user_id", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("username", sa.String(length=32), server_default=sa.text("''"), nullable=False),
        sa.Column("module", sa.String(length=32), server_default=sa.text("''"), nullable=False),
        sa.Column("action", sa.String(length=32), server_default=sa.text("''"), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=False),
        sa.Column("path", sa.String(length=255), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=True),
        sa.Column("target_id", sa.BigInteger(), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("ip", sa.String(length=45), nullable=True),
        sa.Column("status_code", sa.SmallInteger(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sys_oper_log")),
    )
    op.create_index(
        "ix_sys_oper_log_ent_created",
        "sys_oper_log",
        ["enterprise_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_sys_oper_log_ent_user",
        "sys_oper_log",
        ["enterprise_id", "user_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_sys_oper_log_ent_module",
        "sys_oper_log",
        ["enterprise_id", "module", "action"],
        unique=False,
    )
    op.create_index(
        op.f("ix_sys_oper_log_enterprise_id"), "sys_oper_log", ["enterprise_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_sys_oper_log_enterprise_id"), table_name="sys_oper_log")
    op.drop_index("ix_sys_oper_log_ent_module", table_name="sys_oper_log")
    op.drop_index("ix_sys_oper_log_ent_user", table_name="sys_oper_log")
    op.drop_index("ix_sys_oper_log_ent_created", table_name="sys_oper_log")
    op.drop_table("sys_oper_log")

    op.drop_index(op.f("ix_sys_config_enterprise_id"), table_name="sys_config")
    op.drop_index("ix_sys_config_ent_group", table_name="sys_config")
    op.drop_table("sys_config")
