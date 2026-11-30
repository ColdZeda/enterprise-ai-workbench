"""站内消息接口：顶栏铃铛要用的四个。

**不设菜单码**：消息是登录用户就有权看自己的东西，和菜单权限无关。
越权由 `receive_user_id` 卡住——别人的消息 id 传进来只会返回 404/False。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import PrincipalDep
from app.core.responses import ApiEnvelope, ok
from app.schemas.common import PageResult
from app.schemas.notice import NoticeOut
from app.services import notice as service

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.get("/list", response_model=ApiEnvelope, summary="我的消息")
async def list_notices(
    principal: PrincipalDep,
    session: SessionDep,
    is_read: Annotated[int | None, Query(ge=0, le=1)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await service.list_notices(
        session, principal.user_id, is_read=is_read, page=page, page_size=page_size
    )
    page_result = PageResult[NoticeOut](
        items=[NoticeOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    return ok(page_result.model_dump())


@router.get("/unread-count", response_model=ApiEnvelope, summary="未读数（铃铛角标）")
async def unread_count(principal: PrincipalDep, session: SessionDep) -> ApiEnvelope:
    return ok({"unread": await service.unread_count(session, principal.user_id)})


@router.post("/{notice_id}/read", response_model=ApiEnvelope, summary="标记已读")
async def mark_read(principal: PrincipalDep, session: SessionDep, notice_id: int) -> ApiEnvelope:
    changed = await service.mark_read(session, principal.user_id, notice_id)
    await session.commit()
    return ok({"changed": changed})


@router.post("/read-all", response_model=ApiEnvelope, summary="全部已读")
async def mark_all_read(principal: PrincipalDep, session: SessionDep) -> ApiEnvelope:
    changed = await service.mark_all_read(session, principal.user_id)
    await session.commit()
    return ok({"changed": changed})
