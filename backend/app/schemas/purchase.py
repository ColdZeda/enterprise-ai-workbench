"""DTO：主数据与采购链。

金额/数量一律 `Decimal`，不用 `float`：
`0.1 + 0.2 != 0.3` 在采购金额上就是"对不上账"，不是"精度小问题"。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

# ------------------------------------------------------------------ 主数据


class SupplierIn(BaseModel):
    code: str = Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_\-]+$")
    name: str = Field(min_length=1, max_length=100)
    contact_name: str | None = Field(default=None, max_length=50)
    contact_phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=255)
    credit_days: int = Field(default=30, ge=0, le=365)
    status: int = Field(default=1, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=255)


class SupplierUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    contact_name: str | None = Field(default=None, max_length=50)
    contact_phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=255)
    credit_days: int | None = Field(default=None, ge=0, le=365)
    status: int | None = Field(default=None, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=255)


class SupplierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    contact_name: str | None
    contact_phone: str | None
    address: str | None
    credit_days: int
    status: int
    remark: str | None
    created_at: datetime


class ItemIn(BaseModel):
    code: str = Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_\-]+$")
    name: str = Field(min_length=1, max_length=100)
    spec: str | None = Field(default=None, max_length=100)
    unit: str = Field(default="件", min_length=1, max_length=20)
    category: str | None = Field(default=None, max_length=50)
    safety_stock: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=3)
    purchase_price: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=4)
    status: int = Field(default=1, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=255)


class ItemUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    spec: str | None = Field(default=None, max_length=100)
    unit: str | None = Field(default=None, min_length=1, max_length=20)
    category: str | None = Field(default=None, max_length=50)
    safety_stock: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=3)
    purchase_price: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=4)
    status: int | None = Field(default=None, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=255)


class ItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    spec: str | None
    unit: str
    category: str | None
    stock_num: Decimal
    safety_stock: Decimal
    purchase_price: Decimal
    status: int
    remark: str | None
    created_at: datetime


# ------------------------------------------------------------------ 采购申请


class RequestItemIn(BaseModel):
    item_id: int
    qty: Decimal = Field(gt=0, max_digits=18, decimal_places=3)
    # 单价允许为空：为空时取物料的 `purchase_price`（AI 草稿常常只给数量）
    unit_price: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=4)
    remark: str | None = Field(default=None, max_length=255)


class RequestIn(BaseModel):
    supplier_id: int
    dept_id: int | None = None
    reason: str | None = Field(default=None, max_length=255)
    remark: str | None = Field(default=None, max_length=255)
    items: list[RequestItemIn] = Field(min_length=1, max_length=200)


class RequestUpdate(BaseModel):
    supplier_id: int | None = None
    dept_id: int | None = None
    reason: str | None = Field(default=None, max_length=255)
    remark: str | None = Field(default=None, max_length=255)
    items: list[RequestItemIn] | None = Field(default=None, min_length=1, max_length=200)
    # 乐观并发：客户端带上读到的版本号
    version: int


class RequestActionIn(BaseModel):
    version: int
    comment: str | None = Field(default=None, max_length=255)


class RequestItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    line_no: int
    item_id: int
    qty: Decimal
    unit_price: Decimal
    amount: Decimal
    remark: str | None


class RequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    no: str
    dept_id: int | None
    applicant_id: int
    supplier_id: int
    # 接口返回的只读名字；不从客户端接收，也不新增数据库列
    supplier_name: str | None = None
    approval_status: str
    receipt_status: str
    total_amount: Decimal
    need_second_level: bool
    version: int
    reason: str | None
    remark: str | None
    source_draft_id: int | None
    submitted_at: datetime | None
    approved_at: datetime | None
    cancelled_at: datetime | None
    created_at: datetime
    items: list[RequestItemOut] = Field(default_factory=list)


# ------------------------------------------------------------------ 收货与应付


class ReceiptItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    request_item_id: int
    item_id: int
    qty: Decimal
    unit_cost: Decimal
    amount: Decimal


class ReceiptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    receipt_no: str
    request_id: int
    supplier_name: str | None = None
    status: str
    received_at: datetime
    received_by: int
    reversed_at: datetime | None
    remark: str | None
    items: list[ReceiptItemOut] = Field(default_factory=list)


class PayableOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    supplier_id: int
    source_receipt_id: int
    amount: Decimal
    paid_amount: Decimal
    due_date: date
    status: str
    remark: str | None
    created_at: datetime


class MovementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    type: str
    qty: Decimal
    before_qty: Decimal
    after_qty: Decimal
    ref_type: str | None
    ref_id: int | None
    remark: str | None
    created_at: datetime
