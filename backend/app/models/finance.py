"""应付。

状态口径（plan §4.1）：`unpaid / partially_paid / paid / void`，由 `fin_payable` 自己维护，
**不回写采购申请的审批状态**——这是三轴拆分的意义所在。

`CHECK (0 <= paid_amount <= amount)` 写在库里，不是只写在服务层：
金额越界属于"一旦发生就无法解释"的错误，必须在写入那一刻失败。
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
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import EnterpriseScopedMixin, TimestampMixin

PAYABLE_UNPAID: Final = "unpaid"
PAYABLE_PARTIALLY_PAID: Final = "partially_paid"
PAYABLE_PAID: Final = "paid"
PAYABLE_VOID: Final = "void"


class Payable(Base, TimestampMixin, EnterpriseScopedMixin):
    __tablename__ = "fin_payable"
    __table_args__ = (
        # 一张收货单只能生成一张应付：重复入账在这里被物理挡住
        UniqueConstraint(
            "enterprise_id", "source_receipt_id", name="uq_fin_payable_enterprise_id_receipt"
        ),
        Index("ix_fin_payable_status_due_date", "status", "due_date"),
        CheckConstraint("amount >= 0", name="amount_not_negative"),
        CheckConstraint("paid_amount >= 0 AND paid_amount <= amount", name="paid_amount_range"),
        CheckConstraint(
            "status IN ('unpaid', 'partially_paid', 'paid', 'void')", name="status_valid"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    supplier_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("md_supplier.id", ondelete="RESTRICT"), nullable=False
    )
    source_receipt_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("pr_receipt.id", ondelete="RESTRICT"), nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    paid_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, server_default=text("0")
    )
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'unpaid'"))
    remark: Mapped[str | None] = mapped_column(String(255))


class Payment(Base, TimestampMixin, EnterpriseScopedMixin):
    """付款记录（期一只建表 + 用于撤销收货的"是否已付款"判定，付款页在期三）。

    **不给它加 `refund` 状态**（plan §12 决定 24）：退款是独立的业务事件，
    不是付款生命周期的下一态。

    `idempotency_key` 唯一：同一个请求重复提交（网络重试、用户连点）只入账一次。
    """

    __tablename__ = "fin_payment"
    __table_args__ = (
        UniqueConstraint(
            "enterprise_id", "idempotency_key", name="uq_fin_payment_enterprise_id_idem"
        ),
        Index("ix_fin_payment_payable_id", "payable_id"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("status IN ('posted', 'void')", name="status_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    payable_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fin_payable.id", ondelete="RESTRICT"), nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    paid_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'posted'"))
    remark: Mapped[str | None] = mapped_column(String(255))
