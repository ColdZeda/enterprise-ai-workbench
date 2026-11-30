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
    text,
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


# ---------------------------------------------------------------- 4C 库存预警

WARN_OPEN: Final = "open"
WARN_CLOSED: Final = "closed"

LEVEL_WARN: Final = "warn"
LEVEL_CRITICAL: Final = "critical"

LEVELS: Final[dict[str, str]] = {LEVEL_WARN: "预警", LEVEL_CRITICAL: "严重"}


class StockWarn(Base, EnterpriseScopedMixin):
    """库存预警**记录**，不是规则表。

    规则只有一条且早就在库里：`md_item.safety_stock × sys_config.stock.warn_ratio`。
    再建一张"预警规则表"就会出现两个说过敏库存的地方——物料上有一个安全库存，
    规则表里又有一个阈值，改哪个才算数？

    这张表记的是**每次扫描判定出来的结果**：
    - `status=open` 的行，同一个物料只允许一条（部分唯一索引），扫描时更新数量；
    - 库存回到线上之后自动 `closed`，`closed_at` 留痕——"什么时候恢复的"也能查。

    与 `biz_risk` 的分工：`biz_risk` 是**待办中心的风险项**（要人点"已处理"），
    这张表是**库存页的预警台账**（自动开、自动关，不需要人处理）。
    两者都由 `risk.collect()` 的同一份事实驱动，但不共用状态机。
    """

    __tablename__ = "inv_stock_warn"
    __table_args__ = (
        Index(
            "uq_inv_stock_warn_open_item",
            "enterprise_id",
            "item_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
        Index("ix_inv_stock_warn_ent_status", "enterprise_id", "status"),
        CheckConstraint("status IN ('open', 'closed')", name="status_valid"),
        CheckConstraint("level IN ('warn', 'critical')", name="level_valid"),
        CheckConstraint("safety_stock >= 0 AND threshold >= 0", name="threshold_not_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    item_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # 冗余编码与名称：物料改名后历史记录还看得懂当时是哪一条
    item_code: Mapped[str] = mapped_column(String(32), nullable=False)
    item_name: Mapped[str] = mapped_column(String(128), nullable=False)
    stock_num: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    safety_stock: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    # safety_stock × 系数（系数来自 sys_config，改完下一次扫描生效）
    threshold: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    gap_qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False, default=LEVEL_WARN)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=WARN_OPEN)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
