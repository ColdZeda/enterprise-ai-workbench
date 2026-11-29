"""财务接口：应付列表、付款与付款记录。

期一只做"看"：收货自动生成应付，撤销收货把它置 `void`。
付款（`fin_payment` + 幂等）在这里：见 `services/finance.py`。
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
from app.schemas.finance import PaymentIn, PaymentOut, PayResult
from app.schemas.purchase import PayableOut
from app.services import finance as finance_service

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


@router.post("/payables/{payable_id}/payments", response_model=ApiEnvelope, summary="付款")
async def pay_payable(
    payable_id: int,
    payload: PaymentIn,
    principal: PayableAccess,
    session: SessionDep,
) -> ApiEnvelope:
    """付一笔（可多次，付满自动 `paid`）。

    客户端**必须**带 `idempotency_key`：同一个 key 重复提交只入账一次，
    第二次返回原付款单并标 `replayed=true`，不会给你两条流水。
    """
    payment, payable, replayed = await finance_service.pay_payable(
        session, principal, payable_id, payload
    )
    return ok(
        PayResult(
            payment=PaymentOut.model_validate(payment),
            payable_id=payable.id,
            payable_amount=payable.amount,
            paid_amount=payable.paid_amount,
            outstanding=finance_service.outstanding_of(payable),
            payable_status=payable.status,
            replayed=replayed,
        ).model_dump()
    )


@router.get("/payables/{payable_id}/payments", response_model=ApiEnvelope, summary="付款记录")
async def list_payments(
    payable_id: int,
    principal: PayableAccess,
    session: SessionDep,
) -> ApiEnvelope:
    rows = await finance_service.list_payments(session, payable_id)
    return ok([PaymentOut.model_validate(r).model_dump() for r in rows])
