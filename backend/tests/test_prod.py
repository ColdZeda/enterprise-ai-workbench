"""生产工单测试：建单、开始生产、完工入库、重复入库、超量、取消、越权。

重点是**完工入库只能发生一次**——参照项目的 `stockIn()` 点几次加几次库存，
我们靠 `inv_movement` 的 `UNIQUE(ref_type, ref_item_id, type)` 把这件事变成数据库层面的错误。
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from app.core.db import session_scope
from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.core.principal import Principal
from app.models.base import DATA_SCOPE_ALL, DATA_SCOPE_DEPT
from app.models.inventory import InventoryMovement
from app.models.notice import Notice
from app.models.org import User
from app.models.prod import WO_CANCELLED, WO_DONE, WO_IN_PROGRESS, WorkOrder
from app.models.purchase import Item
from app.services import prod as service
from httpx import AsyncClient
from sqlalchemy import select
from tests.conftest import auth_headers, login

pytestmark = pytest.mark.db


async def _principal(username: str, *, data_scope: int, is_super: bool = False) -> Principal:
    async with session_scope() as session:
        user = (await session.execute(select(User).where(User.username == username))).scalar_one()
        return Principal(
            user_id=user.id,
            username=user.username,
            real_name=user.real_name,
            dept_id=user.dept_id,
            is_super=is_super,
            data_scope=data_scope,
        )


async def _warehouse() -> Principal:
    return await _principal("wh01", data_scope=DATA_SCOPE_DEPT)


async def _admin() -> Principal:
    return await _principal("admin", data_scope=DATA_SCOPE_ALL, is_super=True)


async def _item_id(code: str) -> int:
    async with session_scope() as session:
        return (await session.execute(select(Item.id).where(Item.code == code))).scalar_one()


async def _stock(item_id: int) -> Decimal:
    async with session_scope() as session:
        item = await session.get(Item, item_id)
        assert item is not None
        return item.stock_num


async def _new_work_order(principal: Principal, *, qty: str = "5", code: str = "IT-005") -> int:
    item_id = await _item_id(code)
    async with session_scope() as session:
        work_order = await service.create_work_order(
            session, principal, item_id=item_id, produce_num=Decimal(qty)
        )
        await session.commit()
        return work_order.id


# ---- 建单与状态机 ----


async def test_create_work_order_snapshots_item_name(seeded: None) -> None:
    warehouse = await _warehouse()
    async with session_scope() as session:
        work_order = await service.create_work_order(
            session, warehouse, item_id=await _item_id("IT-005"), produce_num=Decimal("5")
        )
        assert work_order.no.startswith("WO-")
        assert work_order.status == "pending"
        assert work_order.item_name == "三相异步电机 1.5kW"
        assert work_order.owner_user_id == warehouse.user_id
        assert work_order.dept_id == warehouse.dept_id


async def test_start_then_status_is_in_progress(seeded: None) -> None:
    warehouse = await _warehouse()
    work_order_id = await _new_work_order(warehouse)
    async with session_scope() as session:
        work_order = await service.start_work_order(session, warehouse, work_order_id)
        assert work_order.status == WO_IN_PROGRESS
        await session.commit()

    # 已经生产中的单不能再"开始"
    with pytest.raises(ConflictError):
        async with session_scope() as session:
            await service.start_work_order(session, warehouse, work_order_id)


async def test_cancelled_work_order_cannot_be_completed(seeded: None) -> None:
    warehouse = await _warehouse()
    work_order_id = await _new_work_order(warehouse)
    async with session_scope() as session:
        work_order = await service.cancel_work_order(session, warehouse, work_order_id)
        assert work_order.status == WO_CANCELLED
        await session.commit()

    with pytest.raises(ConflictError, match="cancelled"):
        async with session_scope() as session:
            await service.complete_work_order(session, warehouse, work_order_id)


# ---- 完工入库 ----


async def test_complete_moves_stock_and_writes_one_movement(seeded: None) -> None:
    warehouse = await _warehouse()
    item_id = await _item_id("IT-005")
    before = await _stock(item_id)
    work_order_id = await _new_work_order(warehouse, qty="5", code="IT-005")

    async with session_scope() as session:
        work_order, qty = await service.complete_work_order(session, warehouse, work_order_id)
        assert qty == Decimal("5")
        assert work_order.status == WO_DONE
        assert work_order.finished_at is not None

    assert await _stock(item_id) == before + Decimal("5")

    async with session_scope() as session:
        movements = list(
            (
                await session.execute(
                    select(InventoryMovement).where(
                        InventoryMovement.ref_type == "prod_work_order",
                        InventoryMovement.ref_id == work_order_id,
                    )
                )
            )
            .scalars()
            .all()
        )
    assert len(movements) == 1
    assert movements[0].type == "in"
    assert movements[0].qty == Decimal("5")
    assert movements[0].before_qty == before
    assert movements[0].after_qty == before + Decimal("5")


async def test_complete_twice_is_rejected_and_stock_unchanged(seeded: None) -> None:
    """参照的 `stockIn()` 点几次加几次；我们第二次必然 409，且库存一个数都不变。"""
    warehouse = await _warehouse()
    item_id = await _item_id("IT-005")
    work_order_id = await _new_work_order(warehouse, qty="5")
    async with session_scope() as session:
        await service.complete_work_order(session, warehouse, work_order_id)
    after_first = await _stock(item_id)

    with pytest.raises(ConflictError):
        async with session_scope() as session:
            await service.complete_work_order(session, warehouse, work_order_id)

    assert await _stock(item_id) == after_first, "第二次入库不能动库存"


async def test_partial_output_is_allowed_but_not_over(seeded: None) -> None:
    """计划 10 实际只产出 8 是真实情况；产出 11 是越界。"""
    warehouse = await _warehouse()
    work_order_id = await _new_work_order(warehouse, qty="10", code="IT-007")

    with pytest.raises(BadRequestError, match="超过待入库量"):
        async with session_scope() as session:
            await service.complete_work_order(session, warehouse, work_order_id, qty=Decimal("11"))

    async with session_scope() as session:
        work_order, qty = await service.complete_work_order(
            session, warehouse, work_order_id, qty=Decimal("8")
        )
        assert qty == Decimal("8")
        assert work_order.finish_num == Decimal("8")
        assert work_order.produce_num == Decimal("10")
        assert work_order.status == WO_DONE


async def test_zero_qty_is_rejected(seeded: None) -> None:
    warehouse = await _warehouse()
    work_order_id = await _new_work_order(warehouse)
    with pytest.raises(BadRequestError, match="大于 0"):
        async with session_scope() as session:
            await service.complete_work_order(session, warehouse, work_order_id, qty=Decimal("0"))


async def test_complete_sends_notice_to_owner(seeded: None) -> None:
    warehouse = await _warehouse()
    work_order_id = await _new_work_order(warehouse)
    async with session_scope() as session:
        await service.complete_work_order(session, warehouse, work_order_id)

    async with session_scope() as session:
        notices = list(
            (
                await session.execute(
                    select(Notice).where(
                        Notice.biz_type == "prod_work_order", Notice.biz_id == work_order_id
                    )
                )
            )
            .scalars()
            .all()
        )
    assert len(notices) == 1
    assert notices[0].receive_user_id == warehouse.user_id
    assert "完工入库" in notices[0].title


# ---- 数据范围与权限 ----


async def test_warehouse_cannot_see_other_department_work_order(seeded: None) -> None:
    admin = await _admin()
    warehouse = await _warehouse()
    # admin 在总经办（dept 1），工单记在总经办名下
    admin_work_order = await _new_work_order(admin)

    with pytest.raises(NotFoundError, match="工单不存在"):
        async with session_scope() as session:
            await service.get_work_order(session, warehouse, admin_work_order)

    async with session_scope() as session:
        _, total = await service.list_work_orders(session, warehouse)
        assert total == 1, "种子那张是仓管自己的；admin 那张不该出现"


# ---- 接口层 ----


async def test_api_rejects_user_without_prod_menu(client: AsyncClient, seeded: None) -> None:
    await login(client, "sales01")  # 销售没有 prod:workorder
    response = await client.get("/api/v1/prod/work-orders", headers=auth_headers(client))
    assert response.status_code == 403


async def test_api_complete_flow(client: AsyncClient, seeded: None) -> None:
    item_id = await _item_id("IT-004")
    before = await _stock(item_id)

    await login(client, "wh01")
    created = await client.post(
        "/api/v1/prod/work-orders",
        json={"item_id": item_id, "produce_num": "3", "remark": "接口测试工单"},
        headers=auth_headers(client),
    )
    assert created.status_code == 200, created.text
    work_order_id = created.json()["data"]["id"]
    assert created.json()["data"]["status"] == "pending"

    completed = await client.post(
        f"/api/v1/prod/work-orders/{work_order_id}/complete",
        json={},
        headers=auth_headers(client),
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["data"]["status"] == "done"
    assert Decimal(str(completed.json()["data"]["qty"])) == Decimal("3")

    assert await _stock(item_id) == before + Decimal("3")

    again = await client.post(
        f"/api/v1/prod/work-orders/{work_order_id}/complete",
        json={},
        headers=auth_headers(client),
    )
    assert again.status_code == 409, again.text
    assert await _stock(item_id) == before + Decimal("3"), "409 之后库存不许再变"

    async with session_scope() as session:
        work_order = await session.get(WorkOrder, work_order_id)
        assert work_order is not None
        assert work_order.status == WO_DONE
