"""采购链：供应商、物料、采购申请与明细、审批、收货与明细。

按 plan §3.3「最小闭合模型」实现。几处刻意的设计，改之前请先读：

1. **金额一律服务端重算**：`amount = qty * unit_price`（Decimal，四舍五入到分），
   客户端传过来的金额只用于对照，不采信。
2. **`pr_request` 三轴状态**：`approval_status` / `receipt_status` / 应付状态在 `fin_payable`，
   三者互不改写（plan §4.1）。
3. **收货唯一性用部分索引**：只约束 `status='posted'` 的那一行。
   若用全表唯一，撤销后就没法重新收货了——这与 §4.1「撤销后 PR 回 approved，可再收」矛盾。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Final

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    select,
    text,
)
from sqlalchemy.orm import Mapped, column_property, mapped_column

from app.core.db import Base
from app.models.base import EnterpriseScopedMixin, TimestampMixin

# ---- 采购申请审批状态（plan §4.1）----
APPROVAL_DRAFT: Final = "draft"
APPROVAL_PENDING: Final = "pending"
APPROVAL_APPROVED: Final = "approved"
APPROVAL_REJECTED: Final = "rejected"
APPROVAL_CANCELLED: Final = "cancelled"

# ---- 收货状态 ----
RECEIPT_STATUS_NONE: Final = "none"
RECEIPT_STATUS_PARTIAL: Final = "partial"  # P0 不用，字段预留
RECEIPT_STATUS_FULL: Final = "full"

# ---- 收货单状态 ----
RECEIPT_POSTED: Final = "posted"
RECEIPT_REVERSED: Final = "reversed"

# 审批二级阈值（plan §12.2 决定 2：P0 仍单级，字段预留）
APPROVAL_SECOND_LEVEL_THRESHOLD: Final = Decimal("5000")


class Supplier(Base, TimestampMixin, EnterpriseScopedMixin):
    __tablename__ = "md_supplier"
    __table_args__ = (
        UniqueConstraint("enterprise_id", "code", name="uq_md_supplier_enterprise_id_code"),
        CheckConstraint("status IN (0, 1)", name="status_valid"),
        CheckConstraint("credit_days >= 0", name="credit_days_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    contact_name: Mapped[str | None] = mapped_column(String(50))
    contact_phone: Mapped[str | None] = mapped_column(String(30))
    address: Mapped[str | None] = mapped_column(String(255))
    # 账期天数：应付到期日 = 收货日 + credit_days
    credit_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("30"))
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("1"))
    remark: Mapped[str | None] = mapped_column(String(255))


class Item(Base, TimestampMixin, EnterpriseScopedMixin):
    """物料（参照项目叫 `erp_product`，这里按物料模型重切）。"""

    __tablename__ = "md_item"
    __table_args__ = (
        UniqueConstraint("enterprise_id", "code", name="uq_md_item_enterprise_id_code"),
        CheckConstraint("status IN (0, 1)", name="status_valid"),
        # 库存不允许为负：P0 没有出库，负数只可能是程序 bug，让它在 DB 层就炸
        CheckConstraint("stock_num >= 0", name="stock_num_not_negative"),
        CheckConstraint("safety_stock >= 0", name="safety_stock_not_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    spec: Mapped[str | None] = mapped_column(String(100))
    unit: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'件'"))
    category: Mapped[str | None] = mapped_column(String(50))
    # 余额存这里，流水里另有 before/after；列表页直读本字段（plan §3.4）
    stock_num: Mapped[Decimal] = mapped_column(
        Numeric(18, 3), nullable=False, server_default=text("0")
    )
    safety_stock: Mapped[Decimal] = mapped_column(
        Numeric(18, 3), nullable=False, server_default=text("0")
    )
    purchase_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, server_default=text("0")
    )
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("1"))
    remark: Mapped[str | None] = mapped_column(String(255))


class PurchaseRequest(Base, TimestampMixin, EnterpriseScopedMixin):
    __tablename__ = "pr_request"
    __table_args__ = (
        UniqueConstraint("enterprise_id", "no", name="uq_pr_request_enterprise_id_no"),
        # 只索引 AI 来源单据：手工单的 source_draft_id 为 NULL，不参与唯一性（plan §12 决定 26）
        Index(
            "uq_pr_request_source_draft_id",
            "enterprise_id",
            "source_draft_id",
            unique=True,
            postgresql_where=text("source_draft_id IS NOT NULL"),
        ),
        Index("ix_pr_request_dept_status", "dept_id", "approval_status"),
        Index("ix_pr_request_supplier_id", "supplier_id"),
        CheckConstraint(
            "approval_status IN ('draft', 'pending', 'approved', 'rejected', 'cancelled')",
            name="approval_status_valid",
        ),
        CheckConstraint(
            "receipt_status IN ('none', 'partial', 'full')", name="receipt_status_valid"
        ),
        CheckConstraint("total_amount >= 0", name="total_amount_not_negative"),
        CheckConstraint("version >= 0", name="version_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    no: Mapped[str] = mapped_column(String(32), nullable=False)
    dept_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sys_dept.id", ondelete="RESTRICT")
    )
    applicant_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sys_user.id", ondelete="RESTRICT"), nullable=False
    )
    supplier_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("md_supplier.id", ondelete="RESTRICT"), nullable=False
    )
    # 只读派生字段：页面要显示供应商名，但收货等角色没有 md:supplier 菜单。
    # 这是相关子查询、不是数据库列（不改表），不放大供应商主数据的读权限。
    supplier_name: Mapped[str] = column_property(
        select(Supplier.name)
        .where(Supplier.id == supplier_id)
        .correlate_except(Supplier)
        .scalar_subquery()
    )
    approval_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'draft'")
    )
    receipt_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'none'")
    )
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, server_default=text("0")
    )
    # 乐观并发：客户端提交时带上读到的 version，不一致返回 409
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    # 是否需要二级审批（>5000）。P0 只做单级，字段与判定先留着
    need_second_level: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    source_draft_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("ai_draft.id", ondelete="RESTRICT")
    )
    reason: Mapped[str | None] = mapped_column(String(255))
    remark: Mapped[str | None] = mapped_column(String(255))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PurchaseRequestItem(Base, TimestampMixin):
    __tablename__ = "pr_request_item"
    __table_args__ = (
        UniqueConstraint("request_id", "line_no", name="uq_pr_request_item_request_id_line_no"),
        CheckConstraint("qty > 0", name="qty_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_not_negative"),
        CheckConstraint("amount >= 0", name="amount_not_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    request_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("pr_request.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("md_item.id", ondelete="RESTRICT"), nullable=False
    )
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    remark: Mapped[str | None] = mapped_column(String(255))


class PurchaseApproval(Base, TimestampMixin):
    """审批记录。重提时 `attempt_no + 1`，历史不覆盖（plan §3.3）。"""

    __tablename__ = "pr_approval"
    __table_args__ = (
        UniqueConstraint("request_id", "attempt_no", "step", name="uq_pr_approval_attempt_step"),
        CheckConstraint("action IN ('approve', 'reject')", name="action_valid"),
        CheckConstraint("step >= 1", name="step_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    request_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("pr_request.id", ondelete="CASCADE"), nullable=False
    )
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    step: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("1"))
    approver_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sys_user.id", ondelete="RESTRICT"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    comment: Mapped[str | None] = mapped_column(String(255))
    acted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Receipt(Base, TimestampMixin, EnterpriseScopedMixin):
    """收货单。P0 整单一次收货。"""

    __tablename__ = "pr_receipt"
    __table_args__ = (
        UniqueConstraint("enterprise_id", "receipt_no", name="uq_pr_receipt_enterprise_id_no"),
        # 部分唯一：同一张申请**同时只能有一张有效收货单**；撤销掉的那张不占位，
        # 否则"撤销后重新收货"这条业务就不通了（plan §4.1）
        Index(
            "uq_pr_receipt_posted_request",
            "enterprise_id",
            "request_id",
            unique=True,
            postgresql_where=text("status = 'posted'"),
        ),
        Index("ix_pr_receipt_request_id", "request_id"),
        CheckConstraint("status IN ('posted', 'reversed')", name="status_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    receipt_no: Mapped[str] = mapped_column(String(32), nullable=False)
    request_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("pr_request.id", ondelete="RESTRICT"), nullable=False
    )
    # 同上：收货单只存 request_id，供应商名从来源申请带出来（只读派生，不是新列）。
    supplier_name: Mapped[str] = column_property(
        select(Supplier.name)
        .join(PurchaseRequest, PurchaseRequest.supplier_id == Supplier.id)
        .where(PurchaseRequest.id == request_id)
        .correlate_except(Supplier, PurchaseRequest)
        .scalar_subquery()
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'posted'"))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    received_by: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sys_user.id", ondelete="RESTRICT"), nullable=False
    )
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reversed_by: Mapped[int | None] = mapped_column(BigInteger)
    remark: Mapped[str | None] = mapped_column(String(255))


class ReceiptItem(Base, TimestampMixin):
    __tablename__ = "pr_receipt_item"
    __table_args__ = (
        UniqueConstraint("receipt_id", "request_item_id", name="uq_pr_receipt_item_receipt_item"),
        CheckConstraint("qty > 0", name="qty_positive"),
        CheckConstraint("unit_cost >= 0", name="unit_cost_not_negative"),
        CheckConstraint("amount >= 0", name="amount_not_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    receipt_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("pr_receipt.id", ondelete="CASCADE"), nullable=False
    )
    request_item_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("pr_request_item.id", ondelete="RESTRICT"), nullable=False
    )
    item_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("md_item.id", ondelete="RESTRICT"), nullable=False
    )
    qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
