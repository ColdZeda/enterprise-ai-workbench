"""合伙人测试：分权生效、订单出库自动分利、业绩台账分利、幂等、结算确认、越权。

两条最该盯住的：

1. **分权是真生效的**——加一条 `partner_config.menu_codes` 就能让一个原本进不去的人进去。
   参照项目存了这两列却从不读，配置页等于摆设。
2. **分利不静默跳过**——没规则 / 低于门槛 / 不是合伙人，都要能说出原因。
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from app.core.db import session_scope
from app.core.errors import ConflictError
from app.core.ids import join_list
from app.core.principal import Principal
from app.core.security import hash_password
from app.models.base import DATA_SCOPE_ALL, DATA_SCOPE_SELF
from app.models.org import Role, User
from app.models.partner import (
    FLOW_CANCELLED,
    FLOW_SETTLED,
    PartnerSettleFlow,
    PartnerSettleRule,
)
from app.models.sales import SalesOrder
from app.seed import DEMO_PASSWORD
from app.services import partner as service
from app.services import sales as sales_service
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


async def _admin() -> Principal:
    return await _principal("admin", data_scope=DATA_SCOPE_ALL, is_super=True)


async def _sales() -> Principal:
    return await _principal("sales01", data_scope=DATA_SCOPE_SELF)


async def _warehouse() -> Principal:
    return await _principal("wh01", data_scope=DATA_SCOPE_SELF)


async def _user_id(username: str) -> int:
    async with session_scope() as session:
        return (
            await session.execute(select(User.id).where(User.username == username))
        ).scalar_one()


async def _make_user(username: str, *, menu_codes: list[str]) -> int:
    """造一个只有一个角色的账号：菜单码只有 `menu_codes`，数据范围本人。"""
    async with session_scope() as session:
        role = Role(
            name=f"测试角色-{username}",
            code=f"test_{username}",
            menu_codes=join_list(menu_codes),
            data_scope=DATA_SCOPE_SELF,
            is_builtin=False,
        )
        session.add(role)
        await session.flush()
        user = User(
            username=username,
            password_hash=hash_password(DEMO_PASSWORD),
            real_name=f"测试-{username}",
            dept_id=None,
            role_ids=join_list([role.id]),
        )
        session.add(user)
        await session.commit()
        return user.id


async def _flows(user_id: int) -> list[PartnerSettleFlow]:
    async with session_scope() as session:
        return list(
            (
                await session.execute(
                    select(PartnerSettleFlow)
                    .where(PartnerSettleFlow.user_id == user_id)
                    .order_by(PartnerSettleFlow.id)
                )
            )
            .scalars()
            .all()
        )


async def _sync_ship_seeded_order() -> int:
    """把种子里那张已确认的单出库（归 sales01），返回订单 id。"""
    warehouse = await _warehouse()
    async with session_scope() as session:
        order = (await session.execute(select(SalesOrder))).scalars().first()
        assert order is not None
        order_id = order.id
    async with session_scope() as session:
        await sales_service.ship_order(session, warehouse, order_id)
        await session.commit()
    return order_id


# ---- 分权 ----


async def test_save_config_marks_user_as_partner(seeded: None) -> None:
    admin = await _admin()
    buyer_id = await _user_id("buyer01")
    async with session_scope() as session:
        await service.save_config(
            session,
            admin,
            user_id=buyer_id,
            partner_type="resource",
            data_scope=1,
            menu_codes=[],
            default_ratio=Decimal("3.00"),
            enable=1,
        )
        await session.commit()

    async with session_scope() as session:
        buyer = await session.get(User, buyer_id)
        assert buyer is not None
        assert buyer.is_partner is True, "is_partner 要与配置同步，不能两处打架"


async def test_partner_config_actually_grants_menu(client: AsyncClient, seeded: None) -> None:
    """分权真生效：给一个进不去的人加菜单码，他就进得去。"""
    user_id = await _make_user("partner_x", menu_codes=["workbench:todo"])

    await login(client, "partner_x")
    denied = await client.get("/api/v1/inv/low-stock", headers=auth_headers(client))
    assert denied.status_code == 403, denied.text

    # admin 给他配一个 inv:stock
    await login(client, "admin")
    saved = await client.post(
        "/api/v1/partner/configs",
        json={
            "user_id": user_id,
            "partner_type": "business",
            "data_scope": 1,
            "menu_codes": ["inv:stock"],
            "default_ratio": "2.00",
            "enable": 1,
        },
        headers=auth_headers(client),
    )
    assert saved.status_code == 200, saved.text

    # 同一个 cookie 再请求：Principal 是每次请求重算的，不用重新登录
    await login(client, "partner_x")
    allowed = await client.get("/api/v1/inv/low-stock", headers=auth_headers(client))
    assert allowed.status_code == 200, allowed.text


async def test_disabled_config_takes_the_menu_back(client: AsyncClient, seeded: None) -> None:
    user_id = await _make_user("partner_y", menu_codes=["workbench:todo"])
    await login(client, "admin")
    await client.post(
        "/api/v1/partner/configs",
        json={
            "user_id": user_id,
            "partner_type": "business",
            "data_scope": 1,
            "menu_codes": ["inv:stock"],
            "default_ratio": "0",
            "enable": 1,
        },
        headers=auth_headers(client),
    )
    await login(client, "partner_y")
    assert (
        await client.get("/api/v1/inv/low-stock", headers=auth_headers(client))
    ).status_code == 200

    await login(client, "admin")
    await client.post(
        "/api/v1/partner/configs",
        json={
            "user_id": user_id,
            "partner_type": "business",
            "data_scope": 1,
            "menu_codes": ["inv:stock"],
            "default_ratio": "0",
            "enable": 0,
        },
        headers=auth_headers(client),
    )
    await login(client, "partner_y")
    assert (
        await client.get("/api/v1/inv/low-stock", headers=auth_headers(client))
    ).status_code == 403


# ---- 按订单分利 ----


async def test_ship_generates_settle_flow_from_order_amount(seeded: None) -> None:
    sales_id = await _user_id("sales01")
    await _sync_ship_seeded_order()

    flows = await _flows(sales_id)
    assert len(flows) == 1
    flow = flows[0]
    assert flow.settle_type == "order"
    assert flow.status == "pending"
    assert flow.base_amount == Decimal("2157.00"), "基数是订单金额，不是毛利"
    assert flow.ratio == Decimal("5.00")
    assert flow.settle_amount == Decimal("107.85"), "2157.00 × 5% = 107.85"


async def test_ship_does_not_double_settle(seeded: None) -> None:
    sales_id = await _user_id("sales01")
    order_id = await _sync_ship_seeded_order()
    # 直接再调一次核算（模拟重放），不该多出流水
    async with session_scope() as session:
        order = await session.get(SalesOrder, order_id)
        assert order is not None
        await service.settle_for_order(
            session,
            user_id=sales_id,
            order_id=order.id,
            order_no=order.no,
            total_amount=Decimal(order.total_amount),
        )
        await session.commit()

    assert len(await _flows(sales_id)) == 1


async def test_no_rule_means_no_flow_and_reason_is_returned(seeded: None) -> None:
    """没配规则就不算，但要能说出原因——参照是 return 了事，账没算也不吭声。"""
    buyer_id = await _user_id("buyer01")
    admin = await _admin()
    async with session_scope() as session:
        await service.save_config(
            session,
            admin,
            user_id=buyer_id,
            partner_type="resource",
            data_scope=1,
            menu_codes=[],
            default_ratio=Decimal("1.00"),
            enable=1,
        )
        await session.commit()

    async with session_scope() as session:
        flow, reason = await service.settle_for_order(
            session, user_id=buyer_id, order_id=999, order_no="SO-X", total_amount=Decimal("100")
        )
        await session.commit()

    assert flow is None
    assert reason is not None and "规则" in reason
    assert await _flows(buyer_id) == []


async def test_min_amount_threshold_skips_with_reason(seeded: None) -> None:
    sales_id = await _user_id("sales01")
    admin = await _admin()
    async with session_scope() as session:
        await service.save_rule(
            session,
            admin,
            user_id=sales_id,
            settle_type="order",
            ratio=Decimal("5.00"),
            min_amount=Decimal("5000.00"),
            enable=1,
        )
        await session.commit()

    async with session_scope() as session:
        flow, reason = await service.settle_for_order(
            session,
            user_id=sales_id,
            order_id=1001,
            order_no="SO-Y",
            total_amount=Decimal("2157.00"),
        )
        await session.commit()

    assert flow is None
    assert reason is not None and "门槛" in reason


# ---- 按业绩分利 ----


async def test_performance_generates_flow_and_matching_estimate(seeded: None) -> None:
    sales_id = await _user_id("sales01")
    admin = await _admin()
    async with session_scope() as session:
        record, reason = await service.create_performance(
            session, admin, user_id=sales_id, performance_amount=Decimal("1000.00")
        )
        await session.commit()

    assert reason is None
    assert record.ratio == Decimal("10.00"), "按业绩的规则是 10%"
    assert record.estimate_amount == Decimal("100.00"), "台账预估与流水金额必须一致"

    flows = await _flows(sales_id)
    assert len(flows) == 1
    assert flows[0].settle_type == "performance"
    assert flows[0].base_amount == Decimal("1000.00")
    assert flows[0].settle_amount == Decimal("100.00")


# ---- 结算确认 ----


async def test_mark_settled_then_cannot_settle_again(seeded: None) -> None:
    sales_id = await _user_id("sales01")
    await _sync_ship_seeded_order()
    flow = (await _flows(sales_id))[0]
    sales = await _sales()

    async with session_scope() as session:
        updated = await service.mark_settled(session, sales, flow.id)
        await session.commit()
        assert updated.status == FLOW_SETTLED
        assert updated.settle_at is not None

    with pytest.raises(ConflictError):
        async with session_scope() as session:
            await service.mark_settled(session, sales, flow.id)


async def test_settled_flow_cannot_be_cancelled(seeded: None) -> None:
    sales_id = await _user_id("sales01")
    await _sync_ship_seeded_order()
    flow = (await _flows(sales_id))[0]
    sales = await _sales()
    async with session_scope() as session:
        await service.mark_settled(session, sales, flow.id)
        await session.commit()

    with pytest.raises(ConflictError, match="已结算"):
        async with session_scope() as session:
            await service.cancel_flow(session, sales, flow.id)


async def test_pending_flow_can_be_cancelled(seeded: None) -> None:
    sales_id = await _user_id("sales01")
    await _sync_ship_seeded_order()
    flow = (await _flows(sales_id))[0]
    sales = await _sales()
    async with session_scope() as session:
        cancelled = await service.cancel_flow(session, sales, flow.id)
        await session.commit()
        assert cancelled.status == FLOW_CANCELLED


# ---- 越权 ----


async def test_partner_sees_only_own_flows(seeded: None) -> None:
    """另一个合伙人看不到 sales01 的流水。"""
    other_id = await _make_user("partner_z", menu_codes=["partner:settle"])
    admin = await _admin()
    async with session_scope() as session:
        await service.save_config(
            session,
            admin,
            user_id=other_id,
            partner_type="business",
            data_scope=1,
            menu_codes=["partner:settle"],
            default_ratio=Decimal("3.00"),
            enable=1,
        )
        await session.commit()

    await _sync_ship_seeded_order()
    other = await _principal("partner_z", data_scope=DATA_SCOPE_SELF)
    async with session_scope() as session:
        rows, total, summary = await service.list_settles(session, other)
    assert total == 0
    assert rows == []
    assert summary["count"] == 0


async def test_api_rejects_user_without_partner_menu(client: AsyncClient, seeded: None) -> None:
    await login(client, "buyer01")
    response = await client.get("/api/v1/partner/settles", headers=auth_headers(client))
    assert response.status_code == 403


async def test_sales_role_can_read_own_settles_via_api(client: AsyncClient, seeded: None) -> None:
    await _sync_ship_seeded_order()
    await login(client, "sales01")
    response = await client.get("/api/v1/partner/settles", headers=auth_headers(client))
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["total"] == 1
    assert data["items"][0]["settle_amount"] is not None
    assert data["summary"]["pending_amount"] is not None


async def test_save_config_requires_admin_menu(client: AsyncClient, seeded: None) -> None:
    buyer_id = await _user_id("buyer01")
    await login(client, "buyer01")
    response = await client.post(
        "/api/v1/partner/configs",
        json={"user_id": buyer_id, "partner_type": "business", "data_scope": 1},
        headers=auth_headers(client),
    )
    assert response.status_code == 403


async def test_rule_upsert_keeps_single_row_per_type(seeded: None) -> None:
    sales_id = await _user_id("sales01")
    admin = await _admin()
    async with session_scope() as session:
        await service.save_rule(
            session,
            admin,
            user_id=sales_id,
            settle_type="order",
            ratio=Decimal("8.00"),
            min_amount=None,
            enable=1,
        )
        await session.commit()

    async with session_scope() as session:
        rules = list(
            (
                await session.execute(
                    select(PartnerSettleRule).where(
                        PartnerSettleRule.user_id == sales_id,
                        PartnerSettleRule.settle_type == "order",
                    )
                )
            )
            .scalars()
            .all()
        )
    assert len(rules) == 1, "同一 (用户, 模式) 只能有一条规则"
    assert rules[0].ratio == Decimal("8.00")
