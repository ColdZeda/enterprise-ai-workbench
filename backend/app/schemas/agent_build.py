"""智能体搭建的出入参。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.models.agent import MODES


class ConfigIn(BaseModel):
    """新建与修改共用：带 `id` 就是改。"""

    id: int | None = None
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=64)
    mode: Literal["simple", "advanced"] = "simple"
    instruction: str = Field(min_length=1, max_length=4000)
    tools: list[str] = Field(default_factory=list)
    chain: list[dict[str, Any]] = Field(default_factory=list)
    enable: int = Field(default=1, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=255)


class ConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    mode: str
    instruction: str
    tools: list[str]
    chain: list[dict[str, Any]]
    enable: int
    remark: str | None
    updated_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def mode_label(self) -> str:
        return MODES.get(self.mode, self.mode)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def step_count(self) -> int:
        return len(self.chain) if self.mode == "advanced" else len(self.tools)


class ToolOut(BaseModel):
    name: str
    policy: str
    menu_code: str
    description: str
    parameters: dict[str, Any]


class RunIn(BaseModel):
    input: str = Field(min_length=1, max_length=2000)


class StepOut(BaseModel):
    seq: int
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    ok: bool
    cost_ms: int = 0
    summary: str | None = None
    error: str | None = None


class RecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    config_id: int
    config_name: str
    mode: str
    input_text: str
    steps: list[StepOut]
    output: str | None
    status: str
    provider: str | None
    fallback_reason: str | None
    cost_ms: int
    created_by: int
    started_at: datetime
    finished_at: datetime | None
