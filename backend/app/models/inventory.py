"""库存流水。

`qty` **恒为正数**，方向由 `type` 决定（plan §4.2）。
这样就不会出现"带符号的数 + 类型"双重取反，反过来算的时候坑少一半。

`UNIQUE(ref_type, ref_item_id, type)` 是防重复入账的最后一道闸：
同一个收货明细不可能写两条 `type=in` 的流水，哪怕服务层逻辑写错了。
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
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import EnterpriseScopedMixin

# 入库 / 出库 / 撤销 / 盘点调整
MOVEMENT_IN: Final = "in"
MOVEMENT_OUT: Final = "out"
MOVEMENT_REVERSE: Final = "reverse"
MOVEMENT_ADJUST: Final = "adjust"

# 来源单据类型
REF_RECEIPT_ITEM: Final = "pr_receipt_item"
REF_SO_ORDER_ITEM: Final = "so_order_item"
REF_PROD_WORK_ORDER: Final = "prod_work_order"


class InventoryMovement(Base, EnterpriseScopedMixin):
    __tablename__ = "inv_movement"
    __table_args__ = (
        UniqueConstraint("ref_type", "ref_item_id", "type", name="uq_inv_movement_ref_item_type"),
        Index("ix_inv_movement_item_id_created_at", "item_id", "created_at"),
        CheckConstraint("type IN ('in', 'out', 'reverse', 'adjust')", name="type_valid"),
        CheckConstraint("qty > 0", name="qty_positive"),
        CheckConstraint("before_qty >= 0 AND after_qty >= 0", name="balance_not_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    item_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("md_item.id", ondelete="RESTRICT"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    before_qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    after_qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    ref_type: Mapped[str | None] = mapped_column(String(30))
    ref_id: Mapped[int | None] = mapped_column(BigInteger)
    ref_item_id: Mapped[int | None] = mapped_column(BigInteger)
    remark: Mapped[str | None] = mapped_column(String(255))
    created_by: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
