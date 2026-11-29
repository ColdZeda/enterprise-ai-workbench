"""DTO：AI 助手。

`scene` 用 `Scene` 枚举而不是裸字符串：未知值由 pydantic 直接 422，
不给"前端随便传个场景名"留口子。
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.ai.scenes import Scene


class AskIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    scene: Scene = Scene.PURCHASE_REPLENISH


class AskOut(BaseModel):
    reply: str
    scene: str
    provider: str
    degraded: bool
    fallback_reason: str | None
    tool_trace: list[dict[str, Any]] = Field(default_factory=list)
    action_ids: list[int] = Field(default_factory=list)


class ActionOut(BaseModel):
    id: int
    trace_id: str | None
    user_id: int
    intent: str | None
    tool_name: str
    policy: str
    args: dict[str, Any] | None
    result: dict[str, Any] | None
    model: str | None
    provider: str | None
    fallback_reason: str | None
    prompt_tokens: int
    completion_tokens: int
    cost_ms: int | None
    sequence: int
    execution_status: str
    review_status: str
    created_at: str | None
