"""智能体搭建：配置 + 试跑记录。

`agent_config` 把参照项目的「简易智能体」与「高级智能体」合成一张表（`mode` 区分），
**节点表不做**：高级形态的 `chain` 是一张有序清单（JSONB），执行逻辑在
`services/agent_build.py` 里按顺序跑——没有分支、没有环，就不是 DAG。

`agent_exec_record` 与既有 `agent_exec_log` 分开：后者是**定时任务**每次执行的日志，
前者是**搭建页试跑**一次的完整记录（`steps` 里带每步工具/参数/耗时/摘要）。
合成一张会让"定时跑的"和"人点的"混在同一列里。

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_config",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("instruction", sa.Text(), nullable=False),
        sa.Column(
            "tools",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "chain",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("enable", sa.SmallInteger(), nullable=False),
        sa.Column("remark", sa.String(length=255), nullable=True),
        sa.Column("created_by", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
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
            "mode IN ('simple', 'advanced')", name=op.f("ck_agent_config_mode_valid")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_config")),
        sa.UniqueConstraint("enterprise_id", "code", name="uq_agent_config_ent_code"),
    )
    op.create_index(
        "ix_agent_config_ent_mode", "agent_config", ["enterprise_id", "mode"], unique=False
    )
    op.create_index(
        op.f("ix_agent_config_enterprise_id"), "agent_config", ["enterprise_id"], unique=False
    )

    op.create_table(
        "agent_exec_record",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("enterprise_id", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.Column("config_id", sa.BigInteger(), nullable=False),
        sa.Column("config_name", sa.String(length=64), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("input_text", sa.Text(), nullable=False),
        sa.Column(
            "steps",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("output", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("provider", sa.String(length=16), nullable=True),
        sa.Column("fallback_reason", sa.String(length=64), nullable=True),
        sa.Column("cost_ms", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("created_by", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('running', 'success', 'failed')",
            name=op.f("ck_agent_exec_record_status_valid"),
        ),
        sa.CheckConstraint(
            "mode IN ('simple', 'advanced')", name=op.f("ck_agent_exec_record_mode_valid")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_exec_record")),
    )
    op.create_index("ix_agent_exec_record_config", "agent_exec_record", ["config_id"], unique=False)
    op.create_index(
        "ix_agent_exec_record_ent_started",
        "agent_exec_record",
        ["enterprise_id", "started_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_agent_exec_record_enterprise_id"),
        "agent_exec_record",
        ["enterprise_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_agent_exec_record_enterprise_id"), table_name="agent_exec_record")
    op.drop_index("ix_agent_exec_record_ent_started", table_name="agent_exec_record")
    op.drop_index("ix_agent_exec_record_config", table_name="agent_exec_record")
    op.drop_table("agent_exec_record")

    op.drop_index(op.f("ix_agent_config_enterprise_id"), table_name="agent_config")
    op.drop_index("ix_agent_config_ent_mode", table_name="agent_config")
    op.drop_table("agent_config")
