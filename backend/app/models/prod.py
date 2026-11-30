"""生产工单。

三件事先说明白（判据见 `plan-changes.md` D-016）：

1. **状态是英文枚举**，不是参照那种 `'待排产'` 中文默认值——中文进 CHECK 约束，
   改个文案就得写迁移（同 D-014.1）。
2. **完工入库只给一次机会**：`finish_num` 是**实际入库量**（允许 ≤ 计划量，少产了也是事实），
   一次性写一条 `inv_movement(ref_type='prod_work_order', ref_item_id=工单 id, type='in')`。
   现成的 `UNIQUE(ref_type, ref_item_id, type)` 就是闸——参照的 `stockIn()` 点几次加几次库存。
3. **分批入库没做**：那需要一张批次表承接多条流水，属范围级改动，记在 `candidates.md`。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Final

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import EnterpriseScopedMixin, TimestampMixin

WO_PENDING: Final = "pending"
WO_IN_PROGRESS: Final = "in_progress"
WO_DONE: Final = "done"
WO_CANCELLED: Final = "cancelled"

WO_LABELS: Final[dict[str, str]] = {
    WO_PENDING: "待排产",
    WO_IN_PROGRESS: "生产中",
    WO_DONE: "已完工",
    WO_CANCELLED: "已取消",
}

# 合法流转：done / cancelled 是终态
WO_FLOW: Final[dict[str, tuple[str, ...]]] = {
    WO_PENDING: (WO_IN_PROGRESS, WO_DONE, WO_CANCELLED),
    WO_IN_PROGRESS: (WO_DONE, WO_CANCELLED),
    WO_DONE: (),
    WO_CANCELLED: (),
}


class WorkOrder(Base, TimestampMixin, EnterpriseScopedMixin):
    __tablename__ = "prod_work_order"
    __table_args__ = (
        UniqueConstraint("enterprise_id", "no", name="uq_prod_work_order_enterprise_no"),
        CheckConstraint(
            "status IN ('pending', 'in_progress', 'done', 'cancelled')", name="status_valid"
        ),
        CheckConstraint("produce_num > 0", name="produce_positive"),
        CheckConstraint("finish_num >= 0 AND finish_num <= produce_num", name="finish_within_plan"),
        Index("ix_prod_work_order_ent_status", "enterprise_id", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    no: Mapped[str] = mapped_column(String(32), nullable=False)
    # 从销售订单生成时记下来源；手工建单为空
    order_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("so_order.id", ondelete="SET NULL")
    )
    item_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("md_item.id", ondelete="RESTRICT"), nullable=False
    )
    # 开工时的物料名快照：物料改名，历史工单还是当时那个名字
    item_name: Mapped[str] = mapped_column(String(128), nullable=False)
    produce_num: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    finish_num: Mapped[Decimal] = mapped_column(
        Numeric(18, 3), nullable=False, default=Decimal("0")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=WO_PENDING)
    # 计划完工按**业务日**（Asia/Shanghai），不存时间点——排产只排到天
    plan_finish_date: Mapped[date | None] = mapped_column(Date)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    owner_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    dept_id: Mapped[int | None] = mapped_column(BigInteger)
    remark: Mapped[str | None] = mapped_column(Text)
