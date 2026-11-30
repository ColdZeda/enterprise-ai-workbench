"""销售订单接口：下单 / 确认 / 出库 / 取消 / 经营日报。

权限分三段：`so:order` 自己开单改单，`so:ship` 仓库出库（跨部门可见），`so:report` 看日报。
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import require_menu
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.models.sales import ORDER_CONFIRMED
from app.schemas.common import PageResult
from app.schemas.sales import (
    OrderDetailOut,
    OrderIn,
    OrderItemOut,
    OrderOut,
    ShipResultOut,
)
from app.services import sales as service

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
OrderAccess = Annotated[Principal, Depends(require_menu(Menu.SO_ORDER, Menu.SO_SHIP))]
OrderWrite = Annotated[Principal, Depends(require_menu(Menu.SO_ORDER))]
ShipAccess = Annotated[Principal, Depends(require_menu(Menu.SO_SHIP))]
ReportAccess = Annotated[Principal, Depends(require_menu(Menu.SO_REPORT, Menu.SO_ORDER))]


@router.get("/orders", response_model=ApiEnvelope, summary="订单列表")
async def list_orders(
    principal: OrderAccess,
    session: SessionDep,
    status: Annotated[str | None, Query(max_length=16)] = None,
    keyword: Annotated[str | None, Query(max_length=64)] = None,
    for_shipping: Annotated[bool, Query()] = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await service.list_orders(
        session,
        principal,
        status=status,
        keyword=keyword,
        for_shipping=for_shipping,
        page=page,
        page_size=page_size,
    )
    page_result = PageResult[OrderOut](
        items=[OrderOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    return ok(page_result.model_dump())


@router.get("/orders/pending-ship", response_model=ApiEnvelope, summary="待出库列表（仓库视角）")
async def pending_ship(
    principal: ShipAccess,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await service.list_orders(
        session,
        principal,
        status=ORDER_CONFIRMED,
        for_shipping=True,
        page=page,
        page_size=page_size,
    )
    page_result = PageResult[OrderOut](
        items=[OrderOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    return ok(page_result.model_dump())


@router.post("/orders", response_model=ApiEnvelope, summary="新建订单（草稿）")
async def create_order(principal: OrderWrite, session: SessionDep, payload: OrderIn) -> ApiEnvelope:
    order = await service.create_order(
        session,
        principal,
        customer_id=payload.customer_id,
        raw_items=[item.model_dump() for item in payload.items],
        delivery_date=payload.delivery_date,
        remark=payload.remark,
    )
    await session.commit()
    return ok(OrderOut.model_validate(order).model_dump())


@router.get("/orders/{order_id}", response_model=ApiEnvelope, summary="订单详情（含明细）")
async def order_detail(principal: OrderAccess, session: SessionDep, order_id: int) -> ApiEnvelope:
    order = await service.get_order(
        session, principal, order_id, check_scope=principal.has_any_menu((Menu.SO_ORDER,))
    )
    items = await service.list_items(session, order_id)
    detail = OrderDetailOut.model_validate(order).model_dump()
    detail["items"] = [OrderItemOut.model_validate(row).model_dump() for row in items]
    return ok(detail)


@router.put("/orders/{order_id}", response_model=ApiEnvelope, summary="修改草稿")
async def update_order(
    principal: OrderWrite, session: SessionDep, order_id: int, payload: OrderIn
) -> ApiEnvelope:
    order = await service.update_order(
        session,
        principal,
        order_id,
        customer_id=payload.customer_id,
        raw_items=[item.model_dump() for item in payload.items],
        delivery_date=payload.delivery_date,
        remark=payload.remark,
    )
    await session.commit()
    return ok(OrderOut.model_validate(order).model_dump())


@router.post("/orders/{order_id}/confirm", response_model=ApiEnvelope, summary="确认订单")
async def confirm_order(principal: OrderWrite, session: SessionDep, order_id: int) -> ApiEnvelope:
    order = await service.confirm_order(session, principal, order_id)
    await session.commit()
    return ok(OrderOut.model_validate(order).model_dump())


@router.post("/orders/{order_id}/ship", response_model=ApiEnvelope, summary="整单出库")
async def ship_order(principal: ShipAccess, session: SessionDep, order_id: int) -> ApiEnvelope:
    order, rows = await service.ship_order(session, principal, order_id)
    await session.commit()
    return ok(
        ShipResultOut(
            no=order.no, status=order.status, shipped_items=rows, movements=rows
        ).model_dump()
    )


@router.post("/orders/{order_id}/cancel", response_model=ApiEnvelope, summary="取消订单")
async def cancel_order(principal: OrderWrite, session: SessionDep, order_id: int) -> ApiEnvelope:
    order = await service.cancel_order(session, principal, order_id)
    await session.commit()
    return ok(OrderOut.model_validate(order).model_dump())


@router.get("/report", response_model=ApiEnvelope, summary="经营日报")
async def report(
    principal: ReportAccess,
    session: SessionDep,
    day: Annotated[date | None, Query()] = None,
) -> ApiEnvelope:
    data = await service.business_report(session, principal, day=day)
    data["list"] = [OrderOut.model_validate(row).model_dump() for row in data["list"]]
    return ok(data)
