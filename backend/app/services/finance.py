"""付款——一条事务里三件事：入账（`fin_payment`）、回写应付、状态流转。

**幂等靠库里那条唯一约束兜底，不靠"先查再插"**：
    UNIQUE (enterprise_id, idempotency_key)
先查只是为了让重放走"返回原单"这条快路径；两个请求同时到，最终仍由唯一约束裁决，
谁撞上就把它当成重放处理（再次查询取回那条已存在的付款）。

金额口径（plan §4.1）：
- 只允许付**未付余额**，超出直接 400，不落半笔；
- `paid_amount` 由服务端累加，客户端传什么金额都只是"这次付多少"，不是"现在共付多少"；
- 付满自动 `paid`，付一部分 `partially_paid`；`void` 的应付一律拒绝。

**不反写采购申请**：三轴分离的意义就是"财务的事不回头改业务的审批状态"。
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.core.principal import Principal
from app.models.finance import (
    PAYABLE_PAID,
    PAYABLE_PARTIALLY_PAID,
    PAYABLE_VOID,
    Payable,
    Payment,
)
from app.schemas.finance import PaymentIn
from app.services.purchase import money

PAYMENT_POSTED = "posted"


def _outstanding(payable: Payable) -> Decimal:
    return money(Decimal(payable.amount) - Decimal(payable.paid_amount))


async def _find_by_key(session: AsyncSession, key: str) -> Payment | None:
    stmt = select(Payment).where(Payment.idempotency_key == key)
    return (await session.execute(stmt)).scalar_one_or_none()


async def pay_payable(
    session: AsyncSession,
    principal: Principal,
    payable_id: int,
    data: PaymentIn,
) -> tuple[Payment, Payable, bool]:
    """返回（付款单, 应付, 是否幂等重放）。"""
    # 1) 先锁应付：同一张应付的付款串行化，超额/重复在这里就输了
    payable = (
        await session.execute(select(Payable).where(Payable.id == payable_id).with_for_update())
    ).scalar_one_or_none()
    if payable is None:
        raise NotFoundError("应付不存在")

    # 2) 幂等快路径：这个 key 已经用过就直接返回原来那笔（状态可能已经不是 pending 了）
    existing = await _find_by_key(session, data.idempotency_key)
    if existing is not None:
        if existing.payable_id != payable_id or Decimal(existing.amount) != Decimal(data.amount):
            raise ConflictError("幂等键已被另一笔付款占用，请换一个 key 重试")
        return existing, payable, True

    # 3) 业务状态
    if payable.status == PAYABLE_VOID:
        raise ConflictError("应付已作废（收货被撤销），不能付款")
    if payable.status == PAYABLE_PAID:
        raise ConflictError("应付已付清，不要重复付款")

    outstanding = _outstanding(payable)
    if Decimal(data.amount) > outstanding:
        raise BadRequestError(f"付款金额超过未付余额：未付 {outstanding}，本次 {data.amount}")

    payment = Payment(
        payable_id=payable.id,
        amount=money(Decimal(data.amount)),
        paid_at=data.paid_at or datetime.now(UTC),
        idempotency_key=data.idempotency_key,
        status=PAYMENT_POSTED,
        remark=data.remark,
    )
    session.add(payment)

    payable.paid_amount = money(Decimal(payable.paid_amount) + Decimal(data.amount))
    payable.status = (
        PAYABLE_PAID if payable.paid_amount >= payable.amount else PAYABLE_PARTIALLY_PAID
    )

    try:
        await session.commit()
    except IntegrityError:
        # 并发下同 key 的另一个请求先落库了：回滚，按重放处理
        await session.rollback()
        replayed = await _find_by_key(session, data.idempotency_key)
        if replayed is None:
            raise ConflictError("付款冲突，请重试") from None
        fresh = await session.get(Payable, payable_id)
        if fresh is None:
            raise NotFoundError("应付不存在") from None
        return replayed, fresh, True

    await session.refresh(payment)
    await session.refresh(payable)
    return payment, payable, False


async def list_payments(session: AsyncSession, payable_id: int) -> list[Payment]:
    stmt = select(Payment).where(Payment.payable_id == payable_id).order_by(Payment.id.desc())
    return list((await session.execute(stmt)).scalars().all())


def outstanding_of(payable: Payable) -> Decimal:
    return _outstanding(payable)
