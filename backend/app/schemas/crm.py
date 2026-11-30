"""CRM 接口的出入参。"""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from app.models.crm import FOLLOW_LABELS, GRADE_C, GRADE_LABELS


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_name: str
    company_name: str | None
    phone: str | None
    tags: str | None
    grade: str
    owner_user_id: int | None
    dept_id: int | None
    is_public: bool
    contact_time: datetime | None
    last_follow_time: datetime | None
    next_follow_time: datetime | None
    remark: str | None
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def grade_label(self) -> str:
        return GRADE_LABELS.get(self.grade, self.grade)


class CustomerIn(BaseModel):
    customer_name: str = Field(min_length=1, max_length=128)
    company_name: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    tags: str | None = Field(default=None, max_length=512)
    grade: str = GRADE_C
    remark: str | None = None

    @field_validator("grade")
    @classmethod
    def _grade_valid(cls, value: str) -> str:
        if value not in GRADE_LABELS:
            raise ValueError("等级只能是 A / B / C / D")
        return value


class CustomerUpdateIn(BaseModel):
    customer_name: str | None = Field(default=None, min_length=1, max_length=128)
    company_name: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    tags: str | None = Field(default=None, max_length=512)
    grade: str | None = None
    remark: str | None = None

    @field_validator("grade")
    @classmethod
    def _grade_valid(cls, value: str | None) -> str | None:
        if value is not None and value not in GRADE_LABELS:
            raise ValueError("等级只能是 A / B / C / D")
        return value


class FollowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_id: int
    user_id: int
    follow_type: str
    content: str
    next_follow_time: datetime | None
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def follow_type_label(self) -> str:
        return FOLLOW_LABELS.get(self.follow_type, self.follow_type)


class FollowIn(BaseModel):
    follow_type: str
    content: str = Field(min_length=1, max_length=2000)
    next_follow_time: datetime | None = None

    @field_validator("follow_type")
    @classmethod
    def _type_valid(cls, value: str) -> str:
        if value not in FOLLOW_LABELS:
            raise ValueError("跟进方式只能是 phone / wechat / visit / other")
        return value


class CustomerDetailOut(CustomerOut):
    follows: list[FollowOut] = []


class IdsIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=100)


class ClaimResultOut(BaseModel):
    # 认领是"先到先得"：并发时后来的那些不会报错，只是没抢到
    claimed: int
    skipped: int


class ReleaseResultOut(BaseModel):
    released: int


class DailyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    report_date: date
    call_cnt: int
    wechat_add_cnt: int
    intention_cust_cnt: int
    visit_cnt: int
    experience: str | None
    tomorrow_plan: str | None


class DailyIn(BaseModel):
    report_date: date | None = None
    call_cnt: int = Field(default=0, ge=0, le=9999)
    wechat_add_cnt: int = Field(default=0, ge=0, le=9999)
    intention_cust_cnt: int = Field(default=0, ge=0, le=9999)
    visit_cnt: int = Field(default=0, ge=0, le=9999)
    experience: str | None = Field(default=None, max_length=2000)
    tomorrow_plan: str | None = Field(default=None, max_length=2000)


class RecycleResultOut(BaseModel):
    # -1 表示"另一个进程正在回收"，不是错误
    recycled: int
    days: int
