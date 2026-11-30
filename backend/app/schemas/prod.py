"""生产工单接口的出入参。"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.models.prod import WO_LABELS


class WorkOrderIn(BaseModel):
    item_id: int
    produce_num: Decimal = Field(gt=0, max_digits=18, decimal_places=3)
    plan_finish_date: date | None = None
    order_id: int | None = None
    remark: str | None = Field(default=None, max_length=500)


class WorkOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    no: str
    order_id: int | None
    item_id: int
    item_name: str
    produce_num: Decimal
    finish_num: Decimal
    status: str
    plan_finish_date: date | None
    finished_at: datetime | None
    owner_user_id: int
    dept_id: int | None
    remark: str | None
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def status_label(self) -> str:
        return WO_LABELS.get(self.status, self.status)


class CompleteIn(BaseModel):
    # 留空 = 入库剩余全部；填了就必须 > 0 且不超产
    qty: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=3)


class CompleteOut(BaseModel):
    no: str
    status: str
    qty: Decimal
    item_id: int
    item_name: str
