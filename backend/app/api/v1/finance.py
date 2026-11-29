"""财务接口：应付列表。

期一只做"看"：收货自动生成应付，撤销收货把它置 `void`。
付款页与付款幂等在期三（`fin_payment` 表已建好，等业务）。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import require_menu
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.models.finance import Payable
from app.schemas.common import PageResult
from app.schemas.purchase import PayableOut

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
PayableAccess = Annotated[Principal, Depends(require_menu(Menu.PAYABLE))]


@router.get("/payables", response_model=ApiEnvelope, summary="应付列表")
async def list_payables(
    principal: PayableAccess,
    session: SessionDep,
    status: Annotated[str | None, Query(max_length=20)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    stmt = select(Payable)
    if status:
        stmt = stmt.where(Payable.status == status)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        (
            await session.execute(
                stmt.order_by(Payable.id.desc()).offset((page - 1) * page_size).limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return ok(
        PageResult[PayableOut](
            items=[PayableOut.model_validate(r) for r in rows],
            total=int(total or 0),
            page=page,
            page_size=page_size,
        ).model_dump()
    )
