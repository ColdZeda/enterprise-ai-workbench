"""生产工单接口。

一个菜单码 `prod:workorder` 管全部动作：仓管建单、开始生产、完工入库、取消。
不拆"开工"和"入库"两个码——同一班人干的事，拆开只会多一道配置。

**完工入库是全项目第三个会加库存的地方**，所以接口必须过 `require_menu`，
不能只靠前端的按钮显隐（那只是体验，不是权限）。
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
from app.schemas.prod import CompleteIn, CompleteOut, WorkOrderIn, WorkOrderOut
from app.services import prod as service

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
WorkOrderAccess = Annotated[Principal, Depends(require_menu(Menu.PROD_WORKORDER))]


@router.get("/work-orders", response_model=ApiEnvelope, summary="工单列表")
async def list_work_orders(
    principal: WorkOrderAccess,
    session: SessionDep,
    status: Annotated[str | None, Query(max_length=16)] = None,
    keyword: Annotated[str | None, Query(max_length=64)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await service.list_work_orders(
        session, principal, status=status, keyword=keyword, page=page, page_size=page_size
    )
    page_result = PageResult[WorkOrderOut](
        items=[WorkOrderOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    return ok(page_result.model_dump())


@router.post("/work-orders", response_model=ApiEnvelope, summary="新建工单")
async def create_work_order(
    principal: WorkOrderAccess, session: SessionDep, payload: WorkOrderIn
) -> ApiEnvelope:
    work_order = await service.create_work_order(
        session,
        principal,
        item_id=payload.item_id,
        produce_num=payload.produce_num,
        plan_finish_date=payload.plan_finish_date,
        order_id=payload.order_id,
        remark=payload.remark,
    )
    await session.commit()
    return ok(WorkOrderOut.model_validate(work_order).model_dump())


@router.get("/work-orders/{work_order_id}", response_model=ApiEnvelope, summary="工单详情")
async def work_order_detail(
    principal: WorkOrderAccess, session: SessionDep, work_order_id: int
) -> ApiEnvelope:
    work_order = await service.get_work_order(session, principal, work_order_id)
    return ok(WorkOrderOut.model_validate(work_order).model_dump())


@router.post("/work-orders/{work_order_id}/start", response_model=ApiEnvelope, summary="开始生产")
async def start_work_order(
    principal: WorkOrderAccess, session: SessionDep, work_order_id: int
) -> ApiEnvelope:
    work_order = await service.start_work_order(session, principal, work_order_id)
    await session.commit()
    return ok(WorkOrderOut.model_validate(work_order).model_dump())


@router.post(
    "/work-orders/{work_order_id}/complete", response_model=ApiEnvelope, summary="完工入库"
)
async def complete_work_order(
    principal: WorkOrderAccess,
    session: SessionDep,
    work_order_id: int,
    payload: CompleteIn | None = None,
) -> ApiEnvelope:
    work_order, qty = await service.complete_work_order(
        session, principal, work_order_id, qty=payload.qty if payload else None
    )
    return ok(
        CompleteOut(
            no=work_order.no,
            status=work_order.status,
            qty=qty,
            item_id=work_order.item_id,
            item_name=work_order.item_name,
        ).model_dump()
    )


@router.post("/work-orders/{work_order_id}/cancel", response_model=ApiEnvelope, summary="取消工单")
async def cancel_work_order(
    principal: WorkOrderAccess, session: SessionDep, work_order_id: int
) -> ApiEnvelope:
    work_order = await service.cancel_work_order(session, principal, work_order_id)
    await session.commit()
    return ok(WorkOrderOut.model_validate(work_order).model_dump())
