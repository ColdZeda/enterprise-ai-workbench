"""业务风险（`biz_risk`）：扫描器的产出，待办中心的"风险"区。

与参照 `partner_risk` 的差别（判据见 `plan-changes.md` D-016.7）：

1. **通用化**：参照只认"合伙人风险"且用三个中文类型；我们改成任意业务对象 + `source`
   标记是哪个扫描器发现的，将来加扫描器不用改表。
2. **用 `fingerprint` 去重**：`source:biz_type:biz_id` 唯一。扫描器每次跑只补"没有 open 记录"的，
   处置过的不再生成——否则每天新增一条同样的到期提醒会把待办淹掉。
3. **处置状态只有一套**，就在待办中心，合伙人页不做第二个入口（plan 附录 A）。
   这里**没有 AI 建议字段**：处置建议由智能体任务写进 `sys_notice`，不落在风险记录上。
"""

from __future__ import annotations

from datetime import datetime
from typing import Final

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import EnterpriseScopedMixin, TimestampMixin

# 扫描器来源
RISK_STOCK_LOW: Final = "stock_low"
RISK_PAYABLE_OVERDUE: Final = "payable_overdue"
RISK_FOLLOW_IDLE: Final = "follow_idle"
RISK_SO_STALE: Final = "so_stale"
RISK_WO_OVERDUE: Final = "wo_overdue"

SOURCE_LABELS: Final[dict[str, str]] = {
    RISK_STOCK_LOW: "库存低于安全线",
    RISK_PAYABLE_OVERDUE: "应付逾期未付",
    RISK_FOLLOW_IDLE: "客户长期未跟进",
    RISK_SO_STALE: "订单确认后未出库",
    RISK_WO_OVERDUE: "工单超期未完工",
}

RISK_HIGH: Final = "high"
RISK_MEDIUM: Final = "medium"
RISK_LOW: Final = "low"

LEVEL_LABELS: Final[dict[str, str]] = {RISK_HIGH: "高", RISK_MEDIUM: "中", RISK_LOW: "低"}

RISK_OPEN: Final = "open"
RISK_HANDLED: Final = "handled"
RISK_IGNORED: Final = "ignored"

STATUS_LABELS: Final[dict[str, str]] = {
    RISK_OPEN: "待处置",
    RISK_HANDLED: "已处置",
    RISK_IGNORED: "已忽略",
}


class BizRisk(Base, TimestampMixin, EnterpriseScopedMixin):
    __tablename__ = "biz_risk"
    __table_args__ = (
        UniqueConstraint("enterprise_id", "fingerprint", name="uq_biz_risk_enterprise_fingerprint"),
        CheckConstraint("status IN ('open', 'handled', 'ignored')", name="status_valid"),
        CheckConstraint("level IN ('high', 'medium', 'low')", name="level_valid"),
        Index("ix_biz_risk_ent_status", "enterprise_id", "status"),
        Index("ix_biz_risk_ent_source", "enterprise_id", "source"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    biz_type: Mapped[str] = mapped_column(String(32), nullable=False)
    biz_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # 展示用的单号/编码快照，省掉每次列表都去 join 业务表
    biz_no: Mapped[str | None] = mapped_column(String(64))
    level: Mapped[str] = mapped_column(String(8), nullable=False, default=RISK_MEDIUM)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    # 该谁来处置：库存风险给管理员（空），客户风险给客户归属人
    owner_user_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=RISK_OPEN)
    handled_by: Mapped[int | None] = mapped_column(BigInteger)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # source:biz_type:biz_id，去重键
    fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
