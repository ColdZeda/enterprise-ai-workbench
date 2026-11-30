"""生产工单服务：建单 → 开始生产 → 完工入库。

**完工入库是全项目第三个"扣/加库存要锁行"的地方**（前两个是收货与出库），
所以这里是同一套写法：锁工单 → 锁物料（按 id 升序，防死锁）→ 改余额 → 写流水 → 提交。

幂等靠 `inv_movement` 的 `UNIQUE(ref_type, ref_item_id, type)`：
`ref_type='prod_work_order'`、`ref_item_id=工单 id`、`type='in'`，
一张工单只可能有一条入库流水。参照项目的 `stockIn()` 没有这道闸，点几次加几次库存。
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.core.logging import get_logger
from app.core.principal import Principal
from app.core.scope import apply_scope, ensure_visible
from app.models.inventory import MOVEMENT_IN, REF_PROD_WORK_ORDER, InventoryMovement
from app.models.notice import BIZ_PROD
from app.models.prod import (
    WO_CANCELLED,
    WO_DONE,
    WO_FLOW,
    WO_IN_PROGRESS,
    WO_PENDING,
    WorkOrder,
)
from app.models.purchase import Item
from app.services import notice as notice_service
from app.services.numbering import next_no

logger = get_logger(__name__)


def _scope(statement: Select[Any], principal: Principal) -> Select[Any]:
    return apply_scope(
        statement, principal, entity=WorkOrder, owner_field="owner_user_id", dept_field="dept_id"
    )


async def list_work_orders(
    session: AsyncSession,
    principal: Principal,
    *,
    status: str | None = None,
    keyword: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[WorkOrder], int]:
    statement: Select[Any] = select(WorkOrder)
    statement = _scope(statement, principal)
    if status:
        statement = statement.where(WorkOrder.status == status)
    if keyword:
        pattern = f"%{keyword.strip()}%"
        statement = statement.where(
            WorkOrder.no.ilike(pattern) | WorkOrder.item_name.ilike(pattern)
        )

    total = (
        await session.execute(select(func.count()).select_from(statement.subquery()))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                statement.order_by(WorkOrder.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), int(total)


async def get_work_order(
    session: AsyncSession,
    principal: Principal,
    work_order_id: int,
    *,
    for_update: bool = False,
) -> WorkOrder:
    statement = select(WorkOrder).where(WorkOrder.id == work_order_id)
    if for_update:
        statement = statement.with_for_update()
    work_order = (await session.execute(statement)).scalar_one_or_none()
    if work_order is None:
        raise NotFoundError("工单不存在")
    if not ensure_visible(principal, dept_id=work_order.dept_id, owner_id=work_order.owner_user_id):
        raise NotFoundError("工单不存在")
    return work_order


async def create_work_order(
    session: AsyncSession,
    principal: Principal,
    *,
    item_id: int,
    produce_num: Decimal,
    plan_finish_date: date | None = None,
    order_id: int | None = None,
    remark: str | None = None,
) -> WorkOrder:
    item = await session.get(Item, item_id)
    if item is None:
        raise NotFoundError("物料不存在")
    if produce_num <= 0:
        raise BadRequestError("计划生产数量必须大于 0")

    work_order = WorkOrder(
        no=await next_no(session, "wo"),
        order_id=order_id,
        item_id=item.id,
        item_name=item.name,
        produce_num=produce_num,
        finish_num=Decimal("0"),
        status=WO_PENDING,
        plan_finish_date=plan_finish_date,
        owner_user_id=principal.user_id,
        dept_id=principal.dept_id,
        remark=remark,
    )
    session.add(work_order)
    await session.flush()
    return work_order


async def _transit(
    session: AsyncSession, principal: Principal, work_order_id: int, target: str
) -> WorkOrder:
    work_order = await get_work_order(session, principal, work_order_id, for_update=True)
    if target not in WO_FLOW.get(work_order.status, ()):
        raise ConflictError(f"工单不能从「{work_order.status}」流转到「{target}」")
    work_order.status = target
    await session.flush()
    return work_order


async def start_work_order(
    session: AsyncSession, principal: Principal, work_order_id: int
) -> WorkOrder:
    return await _transit(session, principal, work_order_id, WO_IN_PROGRESS)


async def cancel_work_order(
    session: AsyncSession, principal: Principal, work_order_id: int
) -> WorkOrder:
    return await _transit(session, principal, work_order_id, WO_CANCELLED)


async def complete_work_order(
    session: AsyncSession,
    principal: Principal,
    work_order_id: int,
    *,
    qty: Decimal | None = None,
) -> tuple[WorkOrder, Decimal]:
    """完工入库：**一次全量**，入库量 ≤ 计划量。返回 (工单, 入库数量)。

    `qty` 缺省就入剩余全部；传了就必须 > 0 且不超过剩余——
    "计划 100 实际只产出 98"是真实情况，不该被挡，但也不能超产。
    """
    work_order = await get_work_order(session, principal, work_order_id, for_update=True)
    if work_order.status in (WO_DONE, WO_CANCELLED):
        raise ConflictError(f"工单已「{work_order.status}」，不能再入库")
    if work_order.status not in (WO_PENDING, WO_IN_PROGRESS):  # pragma: no cover - 防御性分支
        raise ConflictError("工单状态异常，不能入库")

    remaining = Decimal(work_order.produce_num) - Decimal(work_order.finish_num)
    actual = Decimal(str(qty)) if qty is not None else remaining
    if actual <= 0:
        raise BadRequestError("入库数量必须大于 0")
    if actual > remaining:
        raise BadRequestError(f"入库数量超过待入库量：最多 {remaining}")

    # 按 id 升序锁物料是防死锁的关键（与收货一致）
    item = (
        await session.execute(select(Item).where(Item.id == work_order.item_id).with_for_update())
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundError("工单关联的物料已不存在")

    before = Decimal(item.stock_num)
    item.stock_num = before + actual
    session.add(
        InventoryMovement(
            item_id=item.id,
            type=MOVEMENT_IN,
            qty=actual,
            before_qty=before,
            after_qty=item.stock_num,
            ref_type=REF_PROD_WORK_ORDER,
            ref_id=work_order.id,
            ref_item_id=work_order.id,
            remark=f"生产完工入库 {work_order.no}",
            created_by=principal.user_id,
        )
    )
    work_order.finish_num = actual
    work_order.status = WO_DONE
    work_order.finished_at = datetime.now(UTC)

    # 消息跟业务同事务：入库失败就不该有人收到"已入库"
    await notice_service.send(
        session,
        receive_user_id=work_order.owner_user_id,
        title="生产工单已完工入库",
        content=(
            f"工单 {work_order.no}（{work_order.item_name}）已完工入库 {actual}，"
            f"物料《{item.name}》库存更新为 {item.stock_num}。"
        ),
        biz_type=BIZ_PROD,
        biz_id=work_order.id,
        created_by=principal.user_id,
    )

    try:
        await session.commit()
    except IntegrityError as exc:
        # 同一张工单的第二条 type=in 流水会撞 uq_inv_movement_ref_item_type
        await session.rollback()
        raise ConflictError("该工单已入库（并发冲突），本次未入账") from exc

    await session.refresh(work_order)
    logger.info("完工入库 %s：%s 件", work_order.no, actual)
    return work_order, actual
