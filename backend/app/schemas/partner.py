"""合伙人接口的出入参。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.models.partner import FLOW_LABELS, PARTNER_TYPE_LABELS, SETTLE_TYPE_LABELS


class ConfigIn(BaseModel):
    user_id: int
    partner_type: str = "business"
    data_scope: int = Field(default=1, ge=1, le=3)
    menu_codes: list[str] = Field(default_factory=list, max_length=64)
    default_ratio: Decimal = Field(
        default=Decimal("0"), ge=0, le=100, max_digits=5, decimal_places=2
    )
    enable: int = Field(default=1, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=500)


class ConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    real_name: str
    username: str
    partner_type: str
    data_scope: int
    menu_codes: list[str]
    default_ratio: Decimal
    enable: int
    remark: str | None
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def partner_type_label(self) -> str:
        return PARTNER_TYPE_LABELS.get(self.partner_type, self.partner_type)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def data_scope_label(self) -> str:
        return {1: "本人", 2: "本部门", 3: "全企业"}.get(self.data_scope, "本人")


class RuleIn(BaseModel):
    user_id: int
    settle_type: str
    ratio: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)
    min_amount: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    enable: int = Field(default=1, ge=0, le=1)


class RuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    real_name: str
    settle_type: str
    ratio: Decimal
    settle_condition: dict[str, Any] | None
    min_amount: Decimal | None
    enable: int
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def settle_type_label(self) -> str:
        return SETTLE_TYPE_LABELS.get(self.settle_type, self.settle_type)


class PerformanceIn(BaseModel):
    user_id: int
    performance_amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    order_id: int | None = None
    period: str | None = Field(default=None, max_length=7)
    remark: str | None = Field(default=None, max_length=500)


class PerformanceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    real_name: str
    order_id: int | None
    order_no: str | None
    performance_amount: Decimal
    ratio: Decimal
    estimate_amount: Decimal
    period: str
    remark: str | None
    created_at: datetime


class SettleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    real_name: str
    settle_type: str
    order_id: int | None
    performance_id: int | None
    base_amount: Decimal
    ratio: Decimal
    settle_amount: Decimal
    status: str
    settle_at: datetime | None
    remark: str | None
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def settle_type_label(self) -> str:
        return SETTLE_TYPE_LABELS.get(self.settle_type, self.settle_type)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def status_label(self) -> str:
        return FLOW_LABELS.get(self.status, self.status)
