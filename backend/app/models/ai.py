"""AI 动作台账与草稿（**期一只建表，不写任何 AI 代码**）。

放在期一建表的原因：`pr_request.source_draft_id` 需要外键指向 `ai_draft`。
等到期二再建，就得再改一次 `pr_request`，而它是最核心的业务表。

字段按 plan §5.3 / §5.4 定，期二直接往里写，不改结构。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Final

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import EnterpriseScopedMixin, TimestampMixin

# 执行状态
EXEC_RUNNING: Final = "running"
EXEC_SUCCEEDED: Final = "succeeded"
EXEC_FAILED: Final = "failed"

# 复核状态（只有 draft 档的工具才需要复核）
REVIEW_NOT_REQUIRED: Final = "not_required"
REVIEW_PENDING: Final = "pending"
REVIEW_CONFIRMED: Final = "confirmed"
REVIEW_REJECTED: Final = "rejected"
REVIEW_EXPIRED: Final = "expired"
REVIEW_CANCELLED: Final = "cancelled"

# 工具策略（plan §5.2）
POLICY_READ: Final = "read"
POLICY_DRAFT: Final = "draft"


class AiAction(Base, EnterpriseScopedMixin):
    """AI 动作台账：不可变审计记录。

    `execution_status` 与 `review_status` 是两件事（plan §5.4）：
    工具跑成功了不代表业务被改了——`draft` 档只产生草稿，等人确认。
    """

    __tablename__ = "ai_action"
    __table_args__ = (
        Index("ix_ai_action_trace_id", "trace_id"),
        Index("ix_ai_action_user_id_created_at", "user_id", "created_at"),
        CheckConstraint(
            "execution_status IN ('running', 'succeeded', 'failed')", name="exec_status_valid"
        ),
        CheckConstraint(
            "review_status IN ('not_required', 'pending', 'confirmed', 'rejected', "
            "'expired', 'cancelled')",
            name="review_status_valid",
        ),
        CheckConstraint("policy IN ('read', 'draft')", name="policy_valid"),
        CheckConstraint("prompt_tokens >= 0 AND completion_tokens >= 0", name="tokens_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    trace_id: Mapped[str | None] = mapped_column(String(64))
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sys_user.id", ondelete="RESTRICT"), nullable=False
    )
    intent: Mapped[str | None] = mapped_column(String(255))
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False)
    # 工具参数可能含供应商报价、客户信息，展示前要按 permissions 过滤（期二处理）
    args: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    policy: Mapped[str] = mapped_column(String(16), nullable=False)
    result: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    model: Mapped[str | None] = mapped_column(String(64))
    provider: Mapped[str | None] = mapped_column(String(32))
    fallback_reason: Mapped[str | None] = mapped_column(String(255))
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    completion_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    cost_ms: Mapped[int | None] = mapped_column(Integer)
    # 一次运行内第几次工具调用
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    execution_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'running'")
    )
    review_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'not_required'")
    )
    confirmed_by: Mapped[int | None] = mapped_column(BigInteger)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class AiDraft(Base, TimestampMixin, EnterpriseScopedMixin):
    """AI 草稿：**唯一**允许 AI 写入的地方（plan §5 红线）。"""

    __tablename__ = "ai_draft"
    __table_args__ = (
        Index("ix_ai_draft_status_expires_at", "status", "expires_at"),
        CheckConstraint("version >= 0", name="version_valid"),
        CheckConstraint(
            "status IN ('pending', 'confirmed', 'rejected', 'expired', 'cancelled', 'stale')",
            name="status_valid",
        ),
        CheckConstraint("base_entity_version >= 0", name="base_version_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    action_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ai_action.id", ondelete="RESTRICT"), nullable=False
    )
    draft_type: Mapped[str] = mapped_column(String(50), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'pending'")
    )
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    # 确认时比对：库存/价格/供应商变了就标 stale（plan §5.3）
    source_snapshot: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    base_entity_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_by: Mapped[int | None] = mapped_column(BigInteger)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    remark: Mapped[str | None] = mapped_column(Text)
    # 冗余一个金额字段，方便"待审草稿箱"直接排序；精度与 pr_request 对齐
    amount_hint: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
