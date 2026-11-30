"""销售订单服务：建单 → 确认 → 出库。

三条规矩：

1. **金额服务端重算**，不采信客户端传来的合计（与采购单一致）。
2. **出库是仓库的动作，跨部门可见**：销售只能看自己的单，仓库要能给所有销售发货，
   所以 `list_orders(for_shipping=True)` 跳过数据范围，靠 `so:ship` 菜单码做准入。
3. **扣库存必须锁物料行**（`SELECT ... FOR UPDATE`）：两个人同时给同一物料出库，
   不加锁就会都读到"够"，然后库存变负数。
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.core.logging import get_logger
from app.core.principal import Principal
from app.core.scope import apply_scope, ensure_visible
from app.models.crm import CrmCustomer
from app.models.inventory import MOVEMENT_OUT, REF_SO_ORDER_ITEM, InventoryMovement
from app.models.purchase import Item
from app.models.sales import (
    ORDER_CANCELLED,
    ORDER_CONFIRMED,
    ORDER_DRAFT,
    ORDER_SHIPPED,
    SalesOrder,
    SalesOrderItem,
)
from app.services import partner as partner_service
from app.services.numbering import business_date, next_no

logger = get_logger(__name__)

TWO_PLACES = Decimal("0.01")


def _money(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES)


def _scope(statement: Select[Any], principal: Principal) -> Select[Any]:
    return apply_scope(
        statement, principal, entity=SalesOrder, owner_field="owner_user_id", dept_field="dept_id"
    )


async def list_orders(
    session: AsyncSession,
    principal: Principal,
    *,
    status: str | None = None,
    keyword: str | None = None,
    for_shipping: bool = False,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[SalesOrder], int]:
    """订单分页。`for_shipping=True` 是仓库视角：不按数据范围过滤，只看状态。"""
    statement: Select[Any] = select(SalesOrder)
    if not for_shipping:
        statement = _scope(statement, principal)
    if status:
        statement = statement.where(SalesOrder.status == status)
    if keyword:
        pattern = f"%{keyword.strip()}%"
        statement = statement.where(
            SalesOrder.no.ilike(pattern) | SalesOrder.customer_name.ilike(pattern)
        )

    total = (
        await session.execute(select(func.count()).select_from(statement.subquery()))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                statement.order_by(SalesOrder.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), int(total)


async def get_order(
    session: AsyncSession, principal: Principal, order_id: int, *, check_scope: bool = True
) -> SalesOrder:
    order = await session.get(SalesOrder, order_id)
    if order is None:
        raise NotFoundError("订单不存在")
    if check_scope and not ensure_visible(
        principal, dept_id=order.dept_id, owner_id=order.owner_user_id
    ):
        raise NotFoundError("订单不存在")
    return order


async def list_items(session: AsyncSession, order_id: int) -> list[SalesOrderItem]:
    rows = (
        (
            await session.execute(
                select(SalesOrderItem)
                .where(SalesOrderItem.order_id == order_id)
                .order_by(SalesOrderItem.id)
            )
        )
        .scalars()
        .all()
    )
    return list(rows)


async def _resolve_customer(
    session: AsyncSession, principal: Principal, customer_id: int
) -> CrmCustomer:
    customer = await session.get(CrmCustomer, customer_id)
    if customer is None:
        raise NotFoundError("客户不存在")
    if customer.is_public:
        raise BadRequestError("公海客户不能开单，请先认领")
    if customer.owner_user_id != principal.user_id and not principal.sees_all:
        raise BadRequestError("只能给自己名下的客户开单")
    return customer


async def _build_items(
    session: AsyncSession, raw_items: list[dict[str, Any]]
) -> tuple[list[SalesOrderItem], Decimal]:
    """把入参整理成明细并重算金额。单价由单据决定，不取物料主数据（销售价按客户谈）。"""
    item_ids = [int(raw["item_id"]) for raw in raw_items]
    items = {
        item.id: item
        for item in (
            (await session.execute(select(Item).where(Item.id.in_(item_ids)))).scalars().all()
        )
    }
    missing = [item_id for item_id in item_ids if item_id not in items]
    if missing:
        raise BadRequestError(f"物料不存在：{missing}")

    built: list[SalesOrderItem] = []
    total = Decimal("0")
    for raw in raw_items:
        qty = Decimal(str(raw["qty"]))
        if qty <= 0:
            raise BadRequestError("数量必须大于 0")
        price = raw.get("unit_price")
        if price is None:
            raise BadRequestError("销售单必须填单价")
        unit_price = Decimal(str(price))
        amount = _money(qty * unit_price)
        total += amount
        built.append(
            SalesOrderItem(
                item_id=int(raw["item_id"]),
                item_name=items[int(raw["item_id"])].name,
                qty=qty,
                unit_price=unit_price,
                amount=amount,
            )
        )
    return built, _money(total)


async def create_order(
    session: AsyncSession,
    principal: Principal,
    *,
    customer_id: int,
    raw_items: list[dict[str, Any]],
    delivery_date: date | None = None,
    remark: str | None = None,
) -> SalesOrder:
    customer = await _resolve_customer(session, principal, customer_id)
    built, total = await _build_items(session, raw_items)
    order = SalesOrder(
        no=await next_no(session, "so"),
        customer_id=customer.id,
        customer_name=customer.customer_name,
        total_amount=total,
        status=ORDER_DRAFT,
        owner_user_id=principal.user_id,
        dept_id=principal.dept_id,
        delivery_date=delivery_date,
        remark=remark,
    )
    session.add(order)
    await session.flush()
    for row in built:
        row.order_id = order.id
    session.add_all(built)
    await session.flush()
    return order


async def update_order(
    session: AsyncSession,
    principal: Principal,
    order_id: int,
    *,
    customer_id: int | None = None,
    raw_items: list[dict[str, Any]] | None = None,
    delivery_date: date | None = None,
    remark: str | None = None,
) -> SalesOrder:
    order = await get_order(session, principal, order_id)
    if order.status != ORDER_DRAFT:
        raise ConflictError("只有草稿可以改，已确认的单请先取消")
    if customer_id is not None:
        customer = await _resolve_customer(session, principal, customer_id)
        order.customer_id = customer.id
        order.customer_name = customer.customer_name
    if delivery_date is not None:
        order.delivery_date = delivery_date
    if remark is not None:
        order.remark = remark
    if raw_items is not None:
        built, total = await _build_items(session, raw_items)
        for old in await list_items(session, order.id):
            await session.delete(old)
        await session.flush()
        for row in built:
            row.order_id = order.id
        session.add_all(built)
        order.total_amount = total
    await session.flush()
    return order


async def confirm_order(session: AsyncSession, principal: Principal, order_id: int) -> SalesOrder:
    order = await get_order(session, principal, order_id)
    if order.status != ORDER_DRAFT:
        raise ConflictError("只有草稿可以确认")
    if not await list_items(session, order.id):
        raise BadRequestError("订单没有明细，不能确认")
    order.status = ORDER_CONFIRMED
    await session.flush()
    return order


async def cancel_order(session: AsyncSession, principal: Principal, order_id: int) -> SalesOrder:
    order = await get_order(session, principal, order_id)
    if order.status == ORDER_SHIPPED:
        raise ConflictError("已出库的订单不能取消，只能走退货流程（P2）")
    if order.status == ORDER_CANCELLED:
        return order
    order.status = ORDER_CANCELLED
    await session.flush()
    return order


async def ship_order(
    session: AsyncSession, principal: Principal, order_id: int
) -> tuple[SalesOrder, int]:
    """整单出库：扣库存 + 写流水 + 订单置 `shipped`。返回 (订单, 流水条数)。

    不做部分出库（与整单收货对称）。库存不足时**整单不落**，错误信息里说清是哪个物料、
    还差多少——比"操作失败"有用得多。
    """
    order = await get_order(session, principal, order_id, check_scope=False)
    if order.status != ORDER_CONFIRMED:
        raise ConflictError(f"只有「已确认」的订单能出库，当前是「{order.status}」")
    rows = await list_items(session, order.id)
    if not rows:
        raise BadRequestError("订单没有明细，不能出库")

    now = datetime.now(UTC)
    for row in rows:
        item = (
            await session.execute(select(Item).where(Item.id == row.item_id).with_for_update())
        ).scalar_one_or_none()
        if item is None:
            raise NotFoundError(f"物料 {row.item_name} 已不存在")
        if item.stock_num < row.qty:
            raise BadRequestError(f"《{item.name}》库存不足：现有 {item.stock_num}，需要 {row.qty}")
        before = item.stock_num
        item.stock_num = before - row.qty
        session.add(
            InventoryMovement(
                item_id=item.id,
                type=MOVEMENT_OUT,
                qty=row.qty,
                before_qty=before,
                after_qty=item.stock_num,
                ref_type=REF_SO_ORDER_ITEM,
                ref_id=order.id,
                ref_item_id=row.id,
                remark=f"销售出库 {order.no}",
                created_by=principal.user_id,
            )
        )

    order.status = ORDER_SHIPPED
    order.shipped_at = now

    # 出库 = 业绩实现，属于该订单归属人的分成在这里核算（同一事务）。
    # 没配置合伙人 / 没规则时不算，但会把原因写日志——不静默吞掉（D-016.5）。
    _, skip_reason = await partner_service.settle_for_order(
        session,
        user_id=order.owner_user_id,
        order_id=order.id,
        order_no=order.no,
        total_amount=Decimal(order.total_amount),
    )
    if skip_reason:
        logger.info("订单 %s 未核算分成：%s", order.no, skip_reason)

    await session.flush()
    logger.info("销售出库 %s：%s 行", order.no, len(rows))
    return order, len(rows)


def _day_bounds(day: date | None) -> tuple[datetime, datetime]:
    """业务日窗口：按配置时区的 00:00 到次日 00:00，再换成 UTC 去比。

    **不能直接拿 UTC 零点**：上海 12-01 00:13 的单，UTC 还是 11-30 16:13，
    用 UTC 零点会把凌晨 0–8 点的单算进前一天（凌晨跑测试时踩到）。
    """
    settings = get_settings()
    tz = ZoneInfo(settings.business_timezone)
    target = day or business_date()
    start = datetime.combine(target, time.min, tzinfo=tz)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


async def business_report(
    session: AsyncSession, principal: Principal, *, day: date | None = None
) -> dict[str, Any]:
    """经营日报：当天的单、出库、待出库、低库存。

    聚合查询，不建表——日报是"看当下"，存下来的快照会成为负担（谁也不知道要不要回补）。
    """
    start, end = _day_bounds(day)

    created_stmt = select(func.count(), func.coalesce(func.sum(SalesOrder.total_amount), 0)).where(
        SalesOrder.created_at >= start, SalesOrder.created_at < end
    )
    created_count, created_amount = (await session.execute(_scope(created_stmt, principal))).one()

    shipped_stmt = select(func.count(), func.coalesce(func.sum(SalesOrder.total_amount), 0)).where(
        SalesOrder.shipped_at >= start, SalesOrder.shipped_at < end
    )
    shipped_count, shipped_amount = (await session.execute(_scope(shipped_stmt, principal))).one()

    pending_stmt = _scope(
        select(func.count()).select_from(SalesOrder).where(SalesOrder.status == ORDER_CONFIRMED),
        principal,
    )
    pending_count = (await session.execute(pending_stmt)).scalar_one()

    low_stock = (
        await session.execute(
            select(func.count()).select_from(Item).where(Item.stock_num < Item.safety_stock)
        )
    ).scalar_one()

    # 当日订单明细：与上面的汇总同源，避免"总数和明细对不上"
    list_stmt = _scope(
        select(SalesOrder)
        .where(SalesOrder.created_at >= start, SalesOrder.created_at < end)
        .order_by(SalesOrder.id.desc())
        .limit(50),
        principal,
    )
    rows = (await session.execute(list_stmt)).scalars().all()

    return {
        "day": start.date().isoformat(),
        "orders": int(created_count),
        "order_amount": _money(Decimal(str(created_amount))),
        "shipped": int(shipped_count),
        "shipped_amount": _money(Decimal(str(shipped_amount))),
        "pending_ship": int(pending_count),
        "low_stock": int(low_stock),
        "list": list(rows),
    }
