"""风险接口的出入参。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.models.risk import LEVEL_LABELS, SOURCE_LABELS, STATUS_LABELS


class RiskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    biz_type: str
    biz_id: int
    biz_no: str | None
    level: str
    title: str
    detail: str
    owner_user_id: int | None
    status: str
    handled_by: int | None
    handled_at: datetime | None
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def source_label(self) -> str:
        return SOURCE_LABELS.get(self.source, self.source)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def level_label(self) -> str:
        return LEVEL_LABELS.get(self.level, self.level)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def status_label(self) -> str:
        return STATUS_LABELS.get(self.status, self.status)


class RiskHandleIn(BaseModel):
    status: str = Field(default="handled", pattern="^(open|handled|ignored)$")


class ScanResultOut(BaseModel):
    found: int
    created: int
    existing: int
    closed: int
