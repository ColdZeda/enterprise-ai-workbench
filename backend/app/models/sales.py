"""销售订单与明细。

两个现状先说明白（判据见 `plan-changes.md` D-014）：

1. **状态是我们自己定的英文枚举**，不是参照项目那种中文默认值（`default: '待审核'`）——
   中文存进 CHECK 约束里，改文案就得改 DDL。
2. **下单不预占库存**。plan §4.2 把 `reserved_num` 标成 P1，所以 P0 的路径是
   `draft → confirmed → shipped`，出库那一刻才真正扣 `md_item.stock_num`。
   "预占"省掉之后，超卖由出库时的行锁 + 库存校验挡住（先到先得，后手报不足）。

`customer_name` / `item_name` 是**下单时的快照**：客户或物料后来改名，
历史单据显示的还是当时那个名字，这对凭证类单据是必须的。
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

ORDER_DRAFT: Final = "draft"
ORDER_CONFIRMED: Final = "confirmed"
ORDER_SHIPPED: Final = "shipped"
ORDER_CANCELLED: Final = "cancelled"

ORDER_LABELS: Final[dict[str, str]] = {
    ORDER_DRAFT: "草稿",
    ORDER_CONFIRMED: "已确认",
    ORDER_SHIPPED: "已出库",
    ORDER_CANCELLED: "已取消",
}


class SalesOrder(Base, TimestampMixin, EnterpriseScopedMixin):
    __tablename__ = "so_order"
    __table_args__ = (
        UniqueConstraint("enterprise_id", "no", name="uq_so_order_enterprise_no"),
        CheckConstraint(
            "status IN ('draft', 'confirmed', 'shipped', 'cancelled')", name="status_valid"
        ),
        CheckConstraint("total_amount >= 0", name="total_not_negative"),
        Index("ix_so_order_ent_status", "enterprise_id", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    no: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("crm_customer.id", ondelete="RESTRICT"), nullable=False
    )
    # 下单时的客户名，客户改名不改历史单
    customer_name: Mapped[str] = mapped_column(String(128), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=ORDER_DRAFT)
    owner_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # 数据范围收口用：销售是"本人"，将来若给部门看订单也够用
    dept_id: Mapped[int | None] = mapped_column(BigInteger)
    delivery_date: Mapped[date | None] = mapped_column(Date)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    remark: Mapped[str | None] = mapped_column(Text)


class SalesOrderItem(Base, EnterpriseScopedMixin):
    __tablename__ = "so_order_item"
    __table_args__ = (
        UniqueConstraint("order_id", "item_id", name="uq_so_order_item_order_item"),
        CheckConstraint("qty > 0", name="qty_positive"),
        CheckConstraint("unit_price >= 0", name="price_not_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("so_order.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("md_item.id", ondelete="RESTRICT"), nullable=False
    )
    item_name: Mapped[str] = mapped_column(String(128), nullable=False)
    qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
