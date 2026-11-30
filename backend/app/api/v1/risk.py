"""风险接口：待办中心的风险区。

风险只有这一个权威入口（plan 附录 A）。扫描是幂等的：重复跑只会补新增、收口已消失的，
不会把处置过的翻回未处置。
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
from app.schemas.common import PageResult
from app.schemas.risk import RiskHandleIn, RiskOut, ScanResultOut
from app.services import risk as service

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
RiskAccess = Annotated[Principal, Depends(require_menu(Menu.TODO))]


@router.get("/list", response_model=ApiEnvelope, summary="风险列表")
async def list_risks(
    principal: RiskAccess,
    session: SessionDep,
    status: Annotated[str | None, Query(max_length=16)] = None,
    source: Annotated[str | None, Query(max_length=32)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await service.list_risks(
        session, principal, status=status, source=source, page=page, page_size=page_size
    )
    page_result = PageResult[RiskOut](
        items=[RiskOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    return ok(page_result.model_dump())


@router.get("/open-count", response_model=ApiEnvelope, summary="未处置风险数")
async def open_count(principal: RiskAccess, session: SessionDep) -> ApiEnvelope:
    count = await service.open_count(session, principal)
    return ok({"open": count})


@router.post("/scan", response_model=ApiEnvelope, summary="跑一次风险扫描")
async def scan(principal: RiskAccess, session: SessionDep) -> ApiEnvelope:
    result = await service.sync(session)
    await session.commit()
    return ok(ScanResultOut(**result).model_dump())


@router.post("/{risk_id}/handle", response_model=ApiEnvelope, summary="处置风险")
async def handle_risk(
    principal: RiskAccess, session: SessionDep, risk_id: int, payload: RiskHandleIn
) -> ApiEnvelope:
    risk = await service.handle(session, principal, risk_id, status=payload.status)
    await session.commit()
    return ok(RiskOut.model_validate(risk).model_dump())
