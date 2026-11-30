"""库存接口：流水查询、低库存预览、预警台账。

流水是**只读**的：只有收货/撤销收货会在事务里写它。
要想改库存，去走业务单据，不要在这里开"直接改余额"的口子。

4C 起多了一组**预警台账**接口：`/stock-warns` 是"扫过一次之后留下什么"，
与 `/low-stock` 的区别是后者**每次都现算**、不留痕；台账要回答"什么时候低的、什么时候恢复的"。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import get_session
from app.core.deps import require_menu
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.models.inventory import InventoryMovement
from app.models.purchase import Item
from app.schemas.common import PageResult
from app.schemas.inventory import StockWarnOut
from app.schemas.purchase import ItemOut, MovementOut
from app.services import settings as config_service
from app.services import stock_warn as warn_service

ONE = Decimal("1.0")

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
StockAccess = Annotated[Principal, Depends(require_menu(Menu.STOCK))]
WarnAccess = Annotated[Principal, Depends(require_menu(Menu.STOCK_WARN))]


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
    """现算一次，不留痕。**与预警台账同一个口径**（安全库存 × 系数），
    否则工作台说"2 个要补"、台账说"3 个"，两个页面各说各的。

    `biz_risk` 的库存风险项仍用原始安全库存（3C 已验证过的行为，4C 不动它）。
    """
    ratio = await config_service.get_decimal(session, "stock.warn_ratio", default=ONE)
    rows = (
        (
            await session.execute(
                select(Item).where(Item.stock_num < Item.safety_stock * ratio).order_by(Item.id)
            )
        )
        .scalars()
        .all()
    )
    return ok([ItemOut.model_validate(r).model_dump() for r in rows])


@router.post("/stock-warns/scan", response_model=ApiEnvelope, summary="扫一次库存预警")
async def scan_stock_warns(
    request: Request, principal: WarnAccess, session: SessionDep
) -> ApiEnvelope:
    result = await warn_service.scan(session)
    audit.set_detail(
        request,
        f"库存预警扫描：新增 {result['created']}、更新 {result['updated']}、"
        f"自动收口 {result['closed']}，当前 {result['open']} 条进行中",
        module="inv",
        action="scan_stock_warn",
        target_type="inv_stock_warn",
    )
    return ok(result)


@router.get("/stock-warns", response_model=ApiEnvelope, summary="库存预警台账")
async def list_stock_warns(
    principal: WarnAccess,
    session: SessionDep,
    status: Annotated[str | None, Query(max_length=16)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await warn_service.list_warns(
        session, status=status, page=page, page_size=page_size
    )
    page_result = PageResult[StockWarnOut](
        items=[StockWarnOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    return ok(page_result.model_dump())
