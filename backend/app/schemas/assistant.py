"""DTO：AI 助手。

`scene` 用 `Scene` 枚举而不是裸字符串：未知值由 pydantic 直接 422，
不给"前端随便传个场景名"留口子。
"""

from __future__ import annotations

from decimal import Decimal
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


# ------------------------------------------------------------------ 草稿


class DraftLineIn(BaseModel):
    item_code: str | None = Field(default=None, max_length=50)
    item_id: int | None = None
    qty: Decimal = Field(gt=0, max_digits=18, decimal_places=3)


class DraftSuggestIn(BaseModel):
    """确定性入口：不经过模型也能造草稿（演示与测试都靠它）。"""

    items: list[DraftLineIn] = Field(min_length=1, max_length=50)
    supplier_id: int | None = None
    reason: str | None = Field(default=None, max_length=255)


class DraftBasisOut(BaseModel):
    type: str
    ref: str
    label: str


class DraftOut(BaseModel):
    id: int
    action_id: int
    draft_type: str
    status: str
    version: int
    payload: dict[str, Any]
    amount_hint: str | None
    expires_at: str | None
    basis: list[DraftBasisOut] = Field(default_factory=list)
    snapshot_taken_at: str | None
    confirmed_by: int | None
    confirmed_at: str | None
    remark: str | None
    created_at: str | None


class DraftConfirmIn(BaseModel):
    """客户端**只能**提交这三样（plan §5.3）。不接受任何 payload / diff / 金额。"""

    version: int = Field(ge=0)
    idempotency_key: str = Field(min_length=8, max_length=64)


class DraftRejectIn(BaseModel):
    comment: str | None = Field(default=None, max_length=255)


class DraftConfirmOut(BaseModel):
    draft_id: int
    request_id: int
    request_no: str
    total_amount: str
    approval_status: str
    note: str
