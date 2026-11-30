"""业务风险 / 智能体任务与日志 / 站内消息。

`biz_risk` 的 `(企业, fingerprint)` 唯一是扫描器的去重键：
`fingerprint = source:biz_type:biz_id`。没有它，每天的巡检会把同一条低库存提醒
重复堆进待办中心。

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "biz_risk",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("biz_type", sa.String(length=32), nullable=False),
        sa.Column("biz_id", sa.BigInteger(), nullable=False),
        sa.Column("biz_no", sa.String(length=64), nullable=True),
        sa.Column("level", sa.String(length=8), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("owner_user_id", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("handled_by", sa.BigInteger(), nullable=True),
        sa.Column("handled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fingerprint", sa.String(length=128), nullable=False),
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
            "status IN ('open', 'handled', 'ignored')", name=op.f("ck_biz_risk_status_valid")
        ),
        sa.CheckConstraint(
            "level IN ('high', 'medium', 'low')", name=op.f("ck_biz_risk_level_valid")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_biz_risk")),
        sa.UniqueConstraint(
            "enterprise_id", "fingerprint", name="uq_biz_risk_enterprise_fingerprint"
        ),
    )
    op.create_index("ix_biz_risk_ent_status", "biz_risk", ["enterprise_id", "status"], unique=False)
    op.create_index("ix_biz_risk_ent_source", "biz_risk", ["enterprise_id", "source"], unique=False)
    op.create_index(op.f("ix_biz_risk_enterprise_id"), "biz_risk", ["enterprise_id"], unique=False)

    op.create_table(
        "agent_task",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("agent_name", sa.String(length=128), nullable=False),
        sa.Column("template_key", sa.String(length=48), nullable=False),
        sa.Column("trigger_type", sa.String(length=16), nullable=False),
        sa.Column("daily_at", sa.Time(), nullable=True),
        sa.Column("biz_prompt", sa.Text(), nullable=False),
        sa.Column("enable", sa.SmallInteger(), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("enterprise_id", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint(
            "trigger_type IN ('manual', 'daily')", name=op.f("ck_agent_task_trigger_type_valid")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_task")),
    )
    op.create_index(
        "ix_agent_task_ent_enable", "agent_task", ["enterprise_id", "enable"], unique=False
    )
    op.create_index(
        op.f("ix_agent_task_enterprise_id"), "agent_task", ["enterprise_id"], unique=False
    )

    op.create_table(
        "agent_exec_log",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("task_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("trigger_source", sa.String(length=16), nullable=False),
        sa.Column("output", sa.Text(), nullable=True),
        sa.Column("error_msg", sa.Text(), nullable=True),
        sa.Column("provider", sa.String(length=16), nullable=True),
        sa.Column("fallback_reason", sa.String(length=64), nullable=True),
        sa.Column("cost_ms", sa.BigInteger(), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("enterprise_id", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint(
            "status IN ('running', 'success', 'failed')",
            name=op.f("ck_agent_exec_log_status_valid"),
        ),
        sa.CheckConstraint(
            "trigger_source IN ('manual', 'daily')",
            name=op.f("ck_agent_exec_log_trigger_source_valid"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_exec_log")),
    )
    op.create_index("ix_agent_exec_log_task", "agent_exec_log", ["task_id"], unique=False)
    op.create_index(
        "ix_agent_exec_log_ent_started",
        "agent_exec_log",
        ["enterprise_id", "started_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_agent_exec_log_enterprise_id"), "agent_exec_log", ["enterprise_id"], unique=False
    )

    op.create_table(
        "sys_notice",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("receive_user_id", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("biz_type", sa.String(length=32), nullable=True),
        sa.Column("biz_id", sa.BigInteger(), nullable=True),
        sa.Column("is_read", sa.SmallInteger(), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("enterprise_id", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sys_notice")),
    )
    op.create_index(
        "ix_sys_notice_ent_user_read",
        "sys_notice",
        ["enterprise_id", "receive_user_id", "is_read"],
        unique=False,
    )
    op.create_index(
        "ix_sys_notice_ent_biz", "sys_notice", ["enterprise_id", "biz_type", "biz_id"], unique=False
    )
    op.create_index(
        op.f("ix_sys_notice_enterprise_id"), "sys_notice", ["enterprise_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_sys_notice_enterprise_id"), table_name="sys_notice")
    op.drop_index("ix_sys_notice_ent_biz", table_name="sys_notice")
    op.drop_index("ix_sys_notice_ent_user_read", table_name="sys_notice")
    op.drop_table("sys_notice")

    op.drop_index(op.f("ix_agent_exec_log_enterprise_id"), table_name="agent_exec_log")
    op.drop_index("ix_agent_exec_log_ent_started", table_name="agent_exec_log")
    op.drop_index("ix_agent_exec_log_task", table_name="agent_exec_log")
    op.drop_table("agent_exec_log")

    op.drop_index(op.f("ix_agent_task_enterprise_id"), table_name="agent_task")
    op.drop_index("ix_agent_task_ent_enable", table_name="agent_task")
    op.drop_table("agent_task")

    op.drop_index(op.f("ix_biz_risk_enterprise_id"), table_name="biz_risk")
    op.drop_index("ix_biz_risk_ent_source", table_name="biz_risk")
    op.drop_index("ix_biz_risk_ent_status", table_name="biz_risk")
    op.drop_table("biz_risk")
