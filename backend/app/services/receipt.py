"""收货与撤销收货——全项目最不能出错的两段代码。

**收货（一条事务）**：
    锁申请 → 校验状态 → 按 item_id 升序锁物料（防死锁）
    → 写收货单 + 明细 → 更新库存余额 + 写流水 → 建应付 → 申请置 `full`

**撤销收货（一条事务）**：
    锁收货单/应付/物料 → **三条件**判断 → 反向流水 → 收货 `reversed`
    → 应付 `void` → 申请回 `approved`

三条件（plan §4.1 / 决定 23）缺一不可：
`payable.status = unpaid` **且** `paid_amount = 0` **且** 不存在已生效的 `fin_payment`。
只看 status 不算——那正是最容易漏的那条。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError
from app.core.principal import Principal
from app.models.finance import PAYABLE_UNPAID, PAYABLE_VOID, Payable, Payment
from app.models.inventory import (
    MOVEMENT_IN,
    MOVEMENT_REVERSE,
    REF_RECEIPT_ITEM,
    InventoryMovement,
)
from app.models.purchase import (
    APPROVAL_APPROVED,
    RECEIPT_POSTED,
    RECEIPT_REVERSED,
    RECEIPT_STATUS_FULL,
    RECEIPT_STATUS_NONE,
    Item,
    Receipt,
    ReceiptItem,
    Supplier,
)
from app.services.numbering import business_date, next_no
from app.services.purchase import get_request, list_items, money

PAYMENT_POSTED = "posted"


async def _lock_items(session: AsyncSession, item_ids: list[int]) -> dict[int, Item]:
    """按主键升序加行锁。

    顺序固定是防死锁的关键：两笔并发收货如果各自按不同顺序锁 A、B，
    就会互相等对方，形成死锁。统一按 id 升序，谁也不会等成环。
    """
    result = await session.execute(
        select(Item).where(Item.id.in_(sorted(set(item_ids)))).order_by(Item.id).with_for_update()
    )
    return {item.id: item for item in result.scalars().all()}


async def _effective_payment_count(session: AsyncSession, payable_id: int) -> int:
    return int(
        (
            await session.execute(
                select(func.count())
                .select_from(Payment)
                .where(Payment.payable_id == payable_id, Payment.status == PAYMENT_POSTED)
            )
        ).scalar_one()
        or 0
    )


async def post_receipt(session: AsyncSession, principal: Principal, request_id: int) -> Receipt:
    # 收货是仓库动作：路由已要求 inv:stock；仓管跨部门收货，不能被申请所属部门的数据范围挡住。
    # 这是 D-042 明确确认的口径，与销售出库 ship_order(check_scope=False) 对齐。
    request = await get_request(session, principal, request_id, for_update=True, check_scope=False)
    if request.approval_status != APPROVAL_APPROVED:
        raise ConflictError("只有审批通过的申请可以收货")
    if request.receipt_status == RECEIPT_STATUS_FULL:
        raise ConflictError("该申请已收货，不能重复收货")

    request_items = await list_items(session, request.id)
    if not request_items:
        raise ConflictError("申请没有明细，无法收货")

    item_map = await _lock_items(session, [ri.item_id for ri in request_items])
    supplier = await session.get(Supplier, request.supplier_id)
    if supplier is None:
        raise ConflictError("供应商不存在，无法生成应付")

    receipt = Receipt(
        receipt_no=await next_no(session, "receipt"),
        request_id=request.id,
        status=RECEIPT_POSTED,
        received_at=datetime.now(UTC),
        received_by=principal.user_id,
    )
    session.add(receipt)
    await session.flush()  # 需要 receipt.id 与明细 id

    total = Decimal("0")
    receipt_items: list[ReceiptItem] = []
    for request_item in request_items:
        amount = money(request_item.qty * request_item.unit_price)
        total += amount
        receipt_item = ReceiptItem(
            receipt_id=receipt.id,
            request_item_id=request_item.id,
            item_id=request_item.item_id,
            qty=request_item.qty,
            unit_cost=request_item.unit_price,
            amount=amount,
        )
        session.add(receipt_item)
        receipt_items.append(receipt_item)
    await session.flush()

    for receipt_item in receipt_items:
        item = item_map[receipt_item.item_id]
        before = Decimal(item.stock_num)
        after = before + receipt_item.qty
        item.stock_num = after
        session.add(
            InventoryMovement(
                item_id=item.id,
                type=MOVEMENT_IN,
                qty=receipt_item.qty,
                before_qty=before,
                after_qty=after,
                ref_type=REF_RECEIPT_ITEM,
                ref_id=receipt.id,
                ref_item_id=receipt_item.id,
                remark=f"采购收货 {receipt.receipt_no}",
                created_by=principal.user_id,
            )
        )

    # 应付到期日 = 业务日 + 供应商账期
    due = business_date() + timedelta(days=supplier.credit_days or 0)
    session.add(
        Payable(
            supplier_id=supplier.id,
            source_receipt_id=receipt.id,
            amount=money(total),
            paid_amount=Decimal("0"),
            due_date=due,
            status=PAYABLE_UNPAID,
            remark=f"收货单 {receipt.receipt_no}",
        )
    )

    request.receipt_status = RECEIPT_STATUS_FULL
    request.version += 1

    try:
        await session.commit()
    except IntegrityError as exc:
        # 并发收货：部分唯一索引 uq_pr_receipt_posted_request 在这里拦住第二笔
        await session.rollback()
        raise ConflictError("该申请已被收货（并发冲突），本次未入账") from exc

    await session.refresh(receipt)
    return receipt


async def reverse_receipt(session: AsyncSession, principal: Principal, receipt_id: int) -> Receipt:
    receipt = (
        await session.execute(select(Receipt).where(Receipt.id == receipt_id).with_for_update())
    ).scalar_one_or_none()
    if receipt is None:
        raise NotFoundError("收货单不存在")
    if receipt.status != RECEIPT_POSTED:
        raise ConflictError("该收货单已撤销")

    # 收货单自己没有部门字段，数据范围只能落在来源申请上。撤销和收货同属 inv:stock 的
    # 仓库动作：有收货权限的仓管要能撤销自己刚收的跨部门单（否则列表看得到却撤不了）。
    request = await get_request(
        session, principal, receipt.request_id, for_update=True, check_scope=False
    )

    payable = (
        await session.execute(
            select(Payable).where(Payable.source_receipt_id == receipt.id).with_for_update()
        )
    ).scalar_one_or_none()
    if payable is None:
        raise ConflictError("找不到对应应付，数据异常，请人工核对")

    # ---- 三条件，缺一不可 ----
    if payable.status != PAYABLE_UNPAID:
        raise ConflictError(f"应付状态为 {payable.status}，不能撤销；请走贷记/退款流程")
    if payable.paid_amount != 0:
        raise ConflictError("已发生付款金额，不能撤销；请走贷记/退款流程")
    if await _effective_payment_count(session, payable.id) > 0:
        raise ConflictError("已存在有效付款记录，不能撤销；请走贷记/退款流程")

    receipt_items = list(
        (await session.execute(select(ReceiptItem).where(ReceiptItem.receipt_id == receipt.id)))
        .scalars()
        .all()
    )
    item_map = await _lock_items(session, [ri.item_id for ri in receipt_items])

    for receipt_item in receipt_items:
        item = item_map[receipt_item.item_id]
        before = Decimal(item.stock_num)
        after = before - receipt_item.qty
        if after < 0:
            # 库存已被别的业务消耗掉了，撤销会把余额打成负数
            raise ConflictError(
                f"物料 {item.code} 当前库存 {before}，不足以冲销 {receipt_item.qty}；"
                "请先盘点或走人工调整"
            )
        item.stock_num = after
        session.add(
            InventoryMovement(
                item_id=item.id,
                type=MOVEMENT_REVERSE,
                qty=receipt_item.qty,
                before_qty=before,
                after_qty=after,
                ref_type=REF_RECEIPT_ITEM,
                ref_id=receipt.id,
                ref_item_id=receipt_item.id,
                remark=f"撤销收货 {receipt.receipt_no}",
                created_by=principal.user_id,
            )
        )

    receipt.status = RECEIPT_REVERSED
    receipt.reversed_at = datetime.now(UTC)
    receipt.reversed_by = principal.user_id
    payable.status = PAYABLE_VOID
    request.receipt_status = RECEIPT_STATUS_NONE
    request.version += 1

    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("该收货单已被撤销（并发冲突）") from exc

    await session.refresh(receipt)
    return receipt


async def list_receipts(
    session: AsyncSession,
    principal: Principal,
    *,
    request_id: int | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Receipt], int]:
    stmt = select(Receipt)
    if request_id is not None:
        stmt = stmt.where(Receipt.request_id == request_id)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    result = await session.execute(
        stmt.order_by(Receipt.id.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return list(result.scalars().all()), int(total or 0)


async def receipt_detail(
    session: AsyncSession, receipt_id: int
) -> tuple[Receipt, list[ReceiptItem]]:
    receipt = await session.get(Receipt, receipt_id)
    if receipt is None:
        raise NotFoundError("收货单不存在")
    items = list(
        (await session.execute(select(ReceiptItem).where(ReceiptItem.receipt_id == receipt.id)))
        .scalars()
        .all()
    )
    return receipt, items


async def payable_of_receipt(session: AsyncSession, receipt_id: int) -> Payable | None:
    return (
        await session.execute(select(Payable).where(Payable.source_receipt_id == receipt_id))
    ).scalar_one_or_none()


__all__ = [
    "list_receipts",
    "payable_of_receipt",
    "post_receipt",
    "receipt_detail",
    "reverse_receipt",
]
