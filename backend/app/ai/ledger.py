"""台账：`ai_action` 的唯一写入点。

为什么集中：plan §5.6 要求"业务 AI 结果只由同一应用服务写入，禁止各处自行更新"。
散落着写的结果是字段缺失、状态错乱，出问题时无法回答"那次到底调了什么、花了多少 token"。
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import ChatResult
from app.ai.policy import ToolPolicy
from app.core.context import get_trace_id
from app.core.principal import Principal
from app.models.ai import (
    EXEC_FAILED,
    EXEC_SUCCEEDED,
    REVIEW_NOT_REQUIRED,
    REVIEW_PENDING,
    AiAction,
)


def jsonable(value: Any) -> Any:
    """把任意参数洗成 JSONB 能存的形状。

    工具有的返回 `Decimal`（金额）、有的返回 `datetime`，直接塞进 JSONB 会在
    `json.dumps` 那一步炸掉，而且报错位置离现场很远。集中在这里处理一次，
    免得每个工具都要记得自己转型。
    """
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dt.datetime):
        return value.isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set):
        return [jsonable(v) for v in value]
    if value is None or isinstance(value, str | int | float | bool):
        return value
    return str(value)


def _review_status_for(policy: ToolPolicy) -> str:
    # read 档不需要人复核；draft 档必须等确认
    return REVIEW_PENDING if policy is ToolPolicy.DRAFT else REVIEW_NOT_REQUIRED


async def record_action(
    session: AsyncSession,
    *,
    principal: Principal,
    tool_name: str,
    policy: ToolPolicy,
    args: dict[str, Any] | None,
    result: dict[str, Any] | None,
    chat: ChatResult | None = None,
    sequence: int = 1,
    intent: str | None = None,
    succeeded: bool = True,
    error: str | None = None,
) -> AiAction:
    action = AiAction(
        trace_id=get_trace_id(),
        user_id=principal.user_id,
        intent=intent,
        tool_name=tool_name,
        args=jsonable(args),
        policy=policy.value,
        result=jsonable(result),
        model=chat.model if chat else None,
        provider=chat.provider if chat else None,
        fallback_reason=chat.fallback_reason if chat else None,
        prompt_tokens=chat.prompt_tokens if chat else 0,
        completion_tokens=chat.completion_tokens if chat else 0,
        cost_ms=chat.cost_ms if chat else None,
        sequence=sequence,
        execution_status=EXEC_SUCCEEDED if succeeded else EXEC_FAILED,
        review_status=_review_status_for(policy),
    )
    if error:
        action.result = jsonable({**(result or {}), "error": error})
    session.add(action)
    await session.flush()
    return action


def action_to_out(action: AiAction) -> dict[str, Any]:
    return {
        "id": action.id,
        "trace_id": action.trace_id,
        "user_id": action.user_id,
        "intent": action.intent,
        "tool_name": action.tool_name,
        "policy": action.policy,
        "args": action.args,
        "result": action.result,
        "model": action.model,
        "provider": action.provider,
        "fallback_reason": action.fallback_reason,
        "prompt_tokens": action.prompt_tokens,
        "completion_tokens": action.completion_tokens,
        "cost_ms": action.cost_ms,
        "sequence": action.sequence,
        "execution_status": action.execution_status,
        "review_status": action.review_status,
        "created_at": action.created_at.isoformat() if action.created_at else None,
    }
