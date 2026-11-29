"""DTO：付款。

金额一律 `Decimal`。`idempotency_key` 是**客户端**生成的幂等键，服务端用它挡住
"网络重试 / 用户连点"造成的重复入账（库里 `UNIQUE(enterprise_id, idempotency_key)`）。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class PaymentIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    idempotency_key: str = Field(min_length=8, max_length=64)
    paid_at: datetime | None = None
    remark: str | None = Field(default=None, max_length=255)


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    payable_id: int
    amount: Decimal
    paid_at: datetime
    idempotency_key: str
    status: str
    remark: str | None
    created_at: datetime


class PayResult(BaseModel):
    """一次付款之后的账面状态：付款单 + 应付的最新样子。"""

    payment: PaymentOut
    payable_id: int
    payable_amount: Decimal
    paid_amount: Decimal
    outstanding: Decimal
    payable_status: str
    replayed: bool = Field(default=False, description="true 表示这次是幂等重放，没有新入账")
