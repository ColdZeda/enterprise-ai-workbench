"""智能体任务接口的出入参。"""

from __future__ import annotations

from datetime import datetime, time

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.models.agent import LOG_FAILED, LOG_RUNNING, LOG_SUCCESS, TEMPLATES

LOG_LABELS = {LOG_RUNNING: "执行中", LOG_SUCCESS: "成功", LOG_FAILED: "失败"}


class TaskIn(BaseModel):
    agent_name: str = Field(min_length=1, max_length=128)
    template_key: str
    trigger_type: str = Field(default="manual", pattern="^(manual|daily)$")
    daily_at: time | None = None
    biz_prompt: str = Field(min_length=1, max_length=2000)
    enable: int = Field(default=1, ge=0, le=1)


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    agent_name: str
    template_key: str
    trigger_type: str
    daily_at: time | None
    biz_prompt: str
    enable: int
    last_run_at: datetime | None
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def template_name(self) -> str:
        return TEMPLATES.get(self.template_key, {}).get("name", self.template_key)


class LogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int
    status: str
    trigger_source: str
    output: str | None
    error_msg: str | None
    provider: str | None
    fallback_reason: str | None
    cost_ms: int
    started_at: datetime
    finished_at: datetime | None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def status_label(self) -> str:
        return LOG_LABELS.get(self.status, self.status)


class TemplateOut(BaseModel):
    key: str
    name: str
    desc: str
