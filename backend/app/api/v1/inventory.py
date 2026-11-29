"""库存接口：流水查询与低库存预警。

流水是**只读**的：只有收货/撤销收货会在事务里写它。
要想改库存，去走业务单据，不要在这里开"直接改余额"的口子。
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
from app.models.inventory import InventoryMovement
from app.models.purchase import Item
from app.schemas.common import PageResult
from app.schemas.purchase import ItemOut, MovementOut

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
StockAccess = Annotated[Principal, Depends(require_menu(Menu.STOCK))]


@router.get("/movements", response_model=ApiEnvelope, summary="库存流水")
async def list_movements(
    principal: StockAccess,
    session: SessionDep,
    item_id: Annotated[int | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    stmt = select(InventoryMovement)
    if item_id is not None:
        stmt = stmt.where(InventoryMovement.item_id == item_id)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        (
            await session.execute(
                stmt.order_by(InventoryMovement.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return ok(
        PageResult[MovementOut](
            items=[MovementOut.model_validate(r) for r in rows],
            total=int(total or 0),
            page=page,
            page_size=page_size,
        ).model_dump()
    )


@router.get("/low-stock", response_model=ApiEnvelope, summary="低于安全线的物料")
async def low_stock(principal: StockAccess, session: SessionDep) -> ApiEnvelope:
    rows = (
        (
            await session.execute(
                select(Item).where(Item.stock_num < Item.safety_stock).order_by(Item.id)
            )
        )
        .scalars()
        .all()
    )
    return ok([ItemOut.model_validate(r).model_dump() for r in rows])
