"""AI 助手接口。

注意这里**没有**任何"执行 AI 建议""直接建单"的接口：
ask 只回答与查询，草稿生成走 `/assistant/drafts`（期二下半段），
确认草稿走 `/assistant/drafts/{id}/confirm`，而它产生的是**采购申请草稿**，
不是已提交单据。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import require_menu
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.schemas.assistant import ActionOut, AskIn, AskOut
from app.schemas.common import PageResult
from app.services import assistant as assistant_service

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
AssistantAccess = Annotated[Principal, Depends(require_menu(Menu.TODO))]


@router.post("/ask", response_model=ApiEnvelope, summary="问一句（只读工具）")
async def ask(payload: AskIn, principal: AssistantAccess, session: SessionDep) -> ApiEnvelope:
    result = await assistant_service.ask(
        session, principal, scene=payload.scene, message=payload.message
    )
    return ok(
        AskOut(
            reply=result.reply,
            scene=result.scene.value,
            provider=result.provider,
            degraded=result.degraded,
            fallback_reason=result.fallback_reason,
            tool_trace=result.tool_trace,
            action_ids=result.action_ids,
        ).model_dump()
    )


@router.get("/actions", response_model=ApiEnvelope, summary="AI 动作台账")
async def list_actions(
    principal: AssistantAccess,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await assistant_service.list_actions(
        session, principal, page=page, page_size=page_size
    )
    return ok(
        PageResult[ActionOut](
            items=[ActionOut.model_validate(row) for row in rows],
            total=total,
            page=page,
            page_size=page_size,
        ).model_dump()
    )


@router.get("/scenes", response_model=ApiEnvelope, summary="可用场景")
async def scenes(principal: AssistantAccess) -> ApiEnvelope:
    return ok(assistant_service.available_scenes())
