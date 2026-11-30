"""销售订单接口的出入参。"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from app.models.sales import ORDER_LABELS


class OrderItemIn(BaseModel):
    item_id: int
    qty: Decimal = Field(gt=0, max_digits=18, decimal_places=3)
    unit_price: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=4)


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    item_name: str
    qty: Decimal
    unit_price: Decimal
    amount: Decimal


class OrderIn(BaseModel):
    customer_id: int
    items: list[OrderItemIn] = Field(min_length=1, max_length=50)
    delivery_date: date | None = None
    remark: str | None = Field(default=None, max_length=500)

    @field_validator("items")
    @classmethod
    def _no_duplicate_item(cls, value: list[OrderItemIn]) -> list[OrderItemIn]:
        seen = {item.item_id for item in value}
        if len(seen) != len(value):
            raise ValueError("同一物料只能出现一行，请合并数量")
        return value


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    no: str
    customer_id: int
    customer_name: str
    total_amount: Decimal
    status: str
    owner_user_id: int
    dept_id: int | None
    delivery_date: date | None
    shipped_at: datetime | None
    remark: str | None
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def status_label(self) -> str:
        return ORDER_LABELS.get(self.status, self.status)


class OrderDetailOut(OrderOut):
    items: list[OrderItemOut] = []


class ShipResultOut(BaseModel):
    no: str
    status: str
    shipped_items: int
    movements: int
