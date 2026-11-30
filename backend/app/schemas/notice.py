"""站内消息接口的出入参。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, computed_field

from app.models.notice import BIZ_LABELS


class NoticeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    receive_user_id: int
    title: str
    content: str
    biz_type: str | None
    biz_id: int | None
    is_read: int
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def biz_type_label(self) -> str:
        return BIZ_LABELS.get(self.biz_type or "", self.biz_type or "")
