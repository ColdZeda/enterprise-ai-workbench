"""库存相关的出入参（流水与余额的类型在 `schemas/purchase.py` 里，别重复定义）。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, computed_field

from app.models.inventory import LEVELS


class StockWarnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    item_code: str
    item_name: str
    stock_num: Decimal
    safety_stock: Decimal
    threshold: Decimal
    gap_qty: Decimal
    level: str
    status: str
    first_seen_at: datetime
    last_seen_at: datetime
    closed_at: datetime | None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def level_label(self) -> str:
        return LEVELS.get(self.level, self.level)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def status_label(self) -> str:
        return "进行中" if self.status == "open" else "已恢复"
