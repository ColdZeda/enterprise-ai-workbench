"""助手编排：取数 → 结束事务 → 调模型 → 新事务落账。

**这个顺序是全篇最关键的一段代码。**

SQLAlchemy 在第一条 SELECT 时就会 `BEGIN`，直到 commit/rollback 才结束。
如果此时去调模型（可能 20 秒），数据库连接就一直挂着 "idle in transaction"，
连接池被慢慢吃干——这正是 plan §4.4「调 LLM 绝不放在事务内」要防的事。

所以每一步都显式收尾：

    gather(读) → commit/rollback(结束事务) → gateway.chat(纯网络) → write(新事务)

测试 `test_ai_gateway.py::test_llm_call_holds_no_db_transaction` 会在模型调用那一刻
查 `pg_stat_activity`，确认没有本应用的 "idle in transaction" 连接。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import rules
from app.ai.gateway import ChatResult, chat
from app.ai.ledger import action_to_out, record_action
from app.ai.scenes import Scene, tools_of
from app.ai.tools import registry
from app.ai.tools.base import ToolContext
from app.core.config import get_settings
from app.core.errors import BadRequestError
from app.core.logging import get_logger
from app.core.principal import Principal
from app.models.ai import AiAction

logger = get_logger(__name__)

SYSTEM_PROMPT = (
    "你是企业采购助手。只能用提供的工具查数据，不能编造数字。\n"
    "你没有任何写权限：不能创建、修改、删除业务单据，也不能审批。\n"
    "回答用中文，简洁，只说工具返回的事实。"
)


@dataclass
class AskResult:
    reply: str
    scene: Scene
    provider: str
    degraded: bool
    fallback_reason: str | None
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    action_ids: list[int] = field(default_factory=list)


def _tool_messages(call_id: str, name: str, payload: dict[str, Any]) -> dict[str, Any]:
    import json

    return {
        "role": "tool",
        "tool_call_id": call_id,
        "name": name,
        "content": json.dumps(payload, ensure_ascii=False),
    }


async def _end_read_transaction(session: AsyncSession) -> None:
    """提交或回滚当前事务，保证接下来没有任何隐式事务挂着。"""
    if session.in_transaction():
        await session.rollback()


async def _run_tool(
    session: AsyncSession,
    principal: Principal,
    *,
    scene: Scene,
    name: str,
    args: dict[str, Any],
    sequence: int,
    chat_result: ChatResult | None,
) -> tuple[dict[str, Any], int | None]:
    ctx = ToolContext(session=session, principal=principal)
    spec = registry.get(name)
    try:
        payload = await registry.invoke(name, args, ctx, scene=scene)
    except Exception as exc:
        # 工具失败也要留痕：否则"AI 说查不到"和"工具报错"分不开
        action = await record_action(
            session,
            principal=principal,
            tool_name=name,
            policy=spec.policy,
            args=args,
            result=None,
            chat=chat_result,
            sequence=sequence,
            succeeded=False,
            error=f"{type(exc).__name__}: {exc}",
        )
        await session.commit()
        raise
    action = await record_action(
        session,
        principal=principal,
        tool_name=name,
        policy=spec.policy,
        args=args,
        result=payload,
        chat=chat_result,
        sequence=sequence,
    )
    await session.commit()
    return payload, action.id


async def ask(
    session: AsyncSession, principal: Principal, *, scene: Scene, message: str
) -> AskResult:
    settings = get_settings()
    message = message.strip()
    if not message:
        raise BadRequestError("请先输入问题")

    allowed = registry.allowed_for(scene, principal)
    tool_trace: list[dict[str, Any]] = []
    action_ids: list[int] = []

    async with asyncio.timeout(settings.ai_run_timeout_seconds):
        # ---- 第一次模型调用：此刻还没有任何业务查询，事务是干净的 ----
        await _end_read_transaction(session)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": message},
        ]
        openai_tools = [spec.to_openai() for spec in allowed]
        result = await chat(scene=scene, messages=messages, tools=openai_tools or None)

        # ---- 真模型路径：按它选的工具去查，再让它总结（最多 N 轮）----
        rounds = 0
        while (
            result.provider == "real" and result.tool_calls and rounds < settings.ai_max_tool_rounds
        ):
            rounds += 1
            messages.append(
                {
                    "role": "assistant",
                    "content": result.content,
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {"name": call.name, "arguments": call.arguments_raw},
                        }
                        for call in result.tool_calls
                    ],
                }
            )
            for sequence, call in enumerate(result.tool_calls, start=1):
                if call.name not in [spec.name for spec in allowed]:
                    # 模型幻觉出没给它的工具：不执行，如实告知
                    messages.append(
                        _tool_messages(call.id, call.name, {"error": "该工具不在本次允许范围内"})
                    )
                    continue
                payload, action_id = await _run_tool(
                    session,
                    principal,
                    scene=scene,
                    name=call.name,
                    args=call.arguments(),
                    sequence=sequence,
                    chat_result=result,
                )
                if action_id is not None:
                    action_ids.append(action_id)
                tool_trace.append({"tool": call.name, "args": call.arguments(), "result": payload})
                messages.append(_tool_messages(call.id, call.name, payload))

            await _end_read_transaction(session)
            result = await chat(scene=scene, messages=messages, tools=openai_tools or None)

        # ---- 模型给了话术就直接用；否则走规则引擎 ----
        if result.provider == "real" and result.content:
            return AskResult(
                reply=result.content,
                scene=scene,
                provider="real",
                degraded=False,
                fallback_reason=None,
                tool_trace=tool_trace,
                action_ids=action_ids,
            )

        if allowed:
            name, args = rules.detect(message, scene)
            if name is None:
                return AskResult(
                    reply=rules.help_text(),
                    scene=scene,
                    provider="rule",
                    degraded=True,
                    fallback_reason=result.fallback_reason,
                )
            payload, action_id = await _run_tool(
                session,
                principal,
                scene=scene,
                name=name,
                args=args,
                sequence=1,
                chat_result=result,
            )
            if action_id is not None:
                action_ids.append(action_id)
            tool_trace.append({"tool": name, "args": args, "result": payload})
            reply = rules.compose_reply(name, payload)
        else:
            reply = rules.help_text()

        note = rules.compose_degraded_note(result.fallback_reason)
        return AskResult(
            reply=f"{reply}\n\n{note}" if note else reply,
            scene=scene,
            provider="rule",
            degraded=True,
            fallback_reason=result.fallback_reason,
            tool_trace=tool_trace,
            action_ids=action_ids,
        )


async def list_actions(
    session: AsyncSession, principal: Principal, *, page: int = 1, page_size: int = 20
) -> tuple[list[dict[str, Any]], int]:
    """台账查询。非超管只能看自己的——别人的动作链里可能带供应商报价。"""
    from sqlalchemy import func

    stmt = select(AiAction)
    if not principal.is_super:
        stmt = stmt.where(AiAction.user_id == principal.user_id)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        (
            await session.execute(
                stmt.order_by(AiAction.id.desc()).offset((page - 1) * page_size).limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return [action_to_out(row) for row in rows], int(total or 0)


def available_scenes() -> list[str]:
    return [scene.value for scene in Scene]


__all__ = ["AskResult", "ask", "available_scenes", "list_actions", "tools_of"]
