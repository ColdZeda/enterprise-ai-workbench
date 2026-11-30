"""销售订单测试：建单金额、确认、出库扣库存、库存不足、重复出库、跨部门出库、日报。

出库是全项目**唯一会让库存变少**的人工路径，所以重点在失败分支：
库存不足时整单不落、同一单不能出库两次、草稿不能出库。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from app.core.db import session_scope
from app.core.errors import BadRequestError, ConflictError
from app.core.principal import Principal
from app.models.base import DATA_SCOPE_ALL, DATA_SCOPE_DEPT, DATA_SCOPE_SELF
from app.models.crm import CrmCustomer
from app.models.inventory import InventoryMovement
from app.models.org import User
from app.models.purchase import Item
from app.models.sales import ORDER_CONFIRMED, ORDER_DRAFT, ORDER_SHIPPED, SalesOrder
from app.services import sales as service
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


async def _sales() -> Principal:
    return await _principal("sales01", data_scope=DATA_SCOPE_SELF)


async def _warehouse() -> Principal:
    return await _principal("wh01", data_scope=DATA_SCOPE_DEPT)


async def _admin() -> Principal:
    return await _principal("admin", data_scope=DATA_SCOPE_ALL, is_super=True)


async def _item_id(code: str) -> int:
    async with session_scope() as session:
        return (await session.execute(select(Item.id).where(Item.code == code))).scalar_one()


async def _customer_id() -> int:
    async with session_scope() as session:
        return (
            await session.execute(select(CrmCustomer.id).where(CrmCustomer.phone == "13800000001"))
        ).scalar_one()


async def _stock(item_id: int) -> Decimal:
    async with session_scope() as session:
        item = await session.get(Item, item_id)
        assert item is not None
        return item.stock_num


async def _new_order(principal: Principal, *, qty: str = "10") -> int:
    item_id = await _item_id("IT-001")
    customer_id = await _customer_id()
    async with session_scope() as session:
        order = await service.create_order(
            session,
            principal,
            customer_id=customer_id,
            raw_items=[{"item_id": item_id, "qty": Decimal(qty), "unit_price": Decimal("1.5")}],
        )
        return order.id


# ---- 建单 ----


async def test_create_order_computes_amount_on_server(seeded: None) -> None:
    sales = await _sales()
    item_id = await _item_id("IT-001")
    async with session_scope() as session:
        order = await service.create_order(
            session,
            sales,
            customer_id=await _customer_id(),
            raw_items=[
                {"item_id": item_id, "qty": Decimal("3"), "unit_price": Decimal("1.2345")},
            ],
        )
        assert order.no.startswith("SO-")
        assert order.total_amount == Decimal("3.70"), "3 × 1.2345 = 3.7035，服务端取两位"
        assert order.status == ORDER_DRAFT
        assert order.customer_name == "张伟", "客户名是下单时的快照"


async def test_unit_price_is_required(seeded: None) -> None:
    sales = await _sales()
    item_id = await _item_id("IT-001")
    with pytest.raises(BadRequestError, match="单价"):
        async with session_scope() as session:
            await service.create_order(
                session,
                sales,
                customer_id=await _customer_id(),
                raw_items=[{"item_id": item_id, "qty": Decimal("1")}],
            )


# ---- 出库 ----


async def test_confirm_then_ship_moves_stock(seeded: None) -> None:
    sales = await _sales()
    warehouse = await _warehouse()
    item_id = await _item_id("IT-001")
    order_id = await _new_order(sales)
    before = await _stock(item_id)

    async with session_scope() as session:
        await service.confirm_order(session, sales, order_id)
    async with session_scope() as session:
        order, rows = await service.ship_order(session, warehouse, order_id)
        assert order.status == ORDER_SHIPPED
        assert order.shipped_at is not None
        assert rows == 1

    after = await _stock(item_id)
    assert after == before - Decimal("10")

    async with session_scope() as session:
        movements = (
            await session.execute(
                select(InventoryMovement).where(
                    InventoryMovement.ref_type == "so_order_item",
                    InventoryMovement.ref_id == order_id,
                )
            )
        ).scalars()
        saved = list(movements)
    assert len(saved) == 1
    assert saved[0].type == "out"
    assert saved[0].qty == Decimal("10")
    assert saved[0].before_qty == before
    assert saved[0].after_qty == after


async def test_draft_cannot_be_shipped(seeded: None) -> None:
    sales = await _sales()
    warehouse = await _warehouse()
    order_id = await _new_order(sales)
    with pytest.raises(ConflictError, match="已确认"):
        async with session_scope() as session:
            await service.ship_order(session, warehouse, order_id)


async def test_ship_twice_is_rejected(seeded: None) -> None:
    sales = await _sales()
    warehouse = await _warehouse()
    order_id = await _new_order(sales)
    async with session_scope() as session:
        await service.confirm_order(session, sales, order_id)
    async with session_scope() as session:
        await service.ship_order(session, warehouse, order_id)
    with pytest.raises(ConflictError):
        async with session_scope() as session:
            await service.ship_order(session, warehouse, order_id)


async def test_insufficient_stock_keeps_everything(seeded: None) -> None:
    sales = await _sales()
    warehouse = await _warehouse()
    item_id = await _item_id("IT-001")
    order_id = await _new_order(sales, qty="999999")
    before = await _stock(item_id)

    async with session_scope() as session:
        await service.confirm_order(session, sales, order_id)

    with pytest.raises(BadRequestError, match="库存不足"):
        async with session_scope() as session:
            await service.ship_order(session, warehouse, order_id)

    assert await _stock(item_id) == before, "库存不足时一行都不许改"
    async with session_scope() as session:
        order = await session.get(SalesOrder, order_id)
        assert order is not None
        assert order.status == ORDER_CONFIRMED, "订单要留在已确认，等补货后再出"
        movements = (
            await session.execute(
                select(InventoryMovement).where(InventoryMovement.ref_id == order_id)
            )
        ).scalars()
        assert list(movements) == []


async def test_warehouse_can_ship_other_department_order(seeded: None) -> None:
    """销售只能看自己的单，仓库要能给所有销售发货——所以出库不按数据范围卡。"""
    warehouse = await _warehouse()
    async with session_scope() as session:
        seeded_order = (await session.execute(select(SalesOrder))).scalars().first()
        assert seeded_order is not None
        order_id = seeded_order.id
        assert seeded_order.dept_id != warehouse.dept_id, "种子单在销售部，仓管在仓储部"

    async with session_scope() as session:
        order, _ = await service.ship_order(session, warehouse, order_id)
        assert order.status == ORDER_SHIPPED

    # 但仓管的"订单列表"（非出库视角）看不到它
    async with session_scope() as session:
        _, total = await service.list_orders(session, warehouse)
        assert total == 0


# ---- 数据范围 ----


async def test_sales_cannot_see_other_peoples_orders(seeded: None) -> None:
    admin = await _admin()
    sales = await _sales()
    await _new_order(admin)

    async with session_scope() as session:
        rows, total = await service.list_orders(session, sales)
        assert total == 1, "种子里那张单是 sales01 的，管理员那张不该出现"
        assert all(row.owner_user_id == sales.user_id for row in rows)


# ---- 经营日报 ----


def test_day_bounds_follow_business_timezone() -> None:
    """业务日窗口按 Asia/Shanghai 算：12-01 的窗口从 UTC 11-30 16:00 开始。

    凌晨 0–8 点（UTC 还是前一天）跑测试时，用 UTC 零点会把当天的单算到前一天去。
    """
    start, end = service._day_bounds(date(2026, 12, 1))
    assert start.isoformat() == "2026-11-30T16:00:00+00:00"
    assert end.isoformat() == "2026-12-01T16:00:00+00:00"


async def test_business_report_counts_today(seeded: None) -> None:
    sales = await _sales()
    order_id = await _new_order(sales, qty="2")
    async with session_scope() as session:
        await service.confirm_order(session, sales, order_id)

    async with session_scope() as session:
        report = await service.business_report(session, sales)

    assert report["orders"] >= 1
    assert report["order_amount"] > Decimal("0")
    assert report["pending_ship"] >= 1
    assert report["low_stock"] == 2, "IT-002 / IT-003 低于安全线"
    assert any(row.id == order_id for row in report["list"])


# ---- 接口层 ----


async def test_api_rejects_user_without_so_menu(client: AsyncClient, seeded: None) -> None:
    await login(client, "buyer01")  # 采购没有 so:* 菜单码
    response = await client.get("/api/v1/so/orders", headers=auth_headers(client))
    assert response.status_code == 403


async def test_api_sales_order_then_warehouse_ship(
    client: AsyncClient, second_client: AsyncClient, seeded: None
) -> None:
    item_id = await _item_id("IT-001")
    customer_id = await _customer_id()

    await login(client, "sales01")
    created = await client.post(
        "/api/v1/so/orders",
        json={
            "customer_id": customer_id,
            "items": [{"item_id": item_id, "qty": "2", "unit_price": "3.5"}],
            "remark": "接口测试单",
        },
        headers=auth_headers(client),
    )
    assert created.status_code == 200, created.text
    order_id = created.json()["data"]["id"]
    assert created.json()["data"]["status"] == "draft"

    confirmed = await client.post(
        f"/api/v1/so/orders/{order_id}/confirm", headers=auth_headers(client)
    )
    assert confirmed.status_code == 200, confirmed.text

    # 换成仓管登录：待出库列表里应当有这张单
    await login(second_client, "wh01")
    pending = await second_client.get(
        "/api/v1/so/orders/pending-ship", headers=auth_headers(second_client)
    )
    assert pending.status_code == 200, pending.text
    ids = [item["id"] for item in pending.json()["data"]["items"]]
    assert order_id in ids

    shipped = await second_client.post(
        f"/api/v1/so/orders/{order_id}/ship", headers=auth_headers(second_client)
    )
    assert shipped.status_code == 200, shipped.text
    assert shipped.json()["data"]["status"] == "shipped"
