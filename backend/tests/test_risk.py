"""风险扫描测试：扫描、去重、处置后不被翻回、问题消失自动收口、数据范围。

去重（fingerprint）是这一块的核心：没有它，每天的巡检会把同一条低库存提醒
重复堆进待办中心，三天就没人看了。
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from app.core.db import session_scope
from app.core.ids import join_list
from app.core.principal import Principal
from app.core.security import hash_password
from app.models.base import DATA_SCOPE_ALL, DATA_SCOPE_SELF
from app.models.org import Role, User
from app.models.purchase import Item
from app.models.risk import RISK_OPEN, BizRisk
from app.seed import DEMO_PASSWORD
from app.services import risk as service
from httpx import AsyncClient
from sqlalchemy import func, select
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


async def _make_user(username: str, *, menu_codes: list[str]) -> int:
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


async def _all_risks() -> list[BizRisk]:
    async with session_scope() as session:
        return list((await session.execute(select(BizRisk).order_by(BizRisk.id))).scalars().all())


# ---- 扫描 ----


async def test_scan_finds_stock_and_idle_customer(seeded: None) -> None:
    async with session_scope() as session:
        result = await service.sync(session)
        await session.commit()

    # 种子里 IT-002 / IT-003 低于安全线；李娜 40 天没跟进
    assert result["found"] == 3
    assert result["created"] == 3

    risks = await _all_risks()
    sources = sorted(risk.source for risk in risks)
    assert sources == ["follow_idle", "stock_low", "stock_low"]
    assert all(risk.status == RISK_OPEN for risk in risks)

    idle = next(risk for risk in risks if risk.source == "follow_idle")
    assert idle.owner_user_id is not None, "客户风险要有归属人，否则没人认领"
    assert "李娜" in idle.title or "海翔" in idle.title


async def test_scan_is_idempotent(seeded: None) -> None:
    async with session_scope() as session:
        first = await service.sync(session)
        await session.commit()
    async with session_scope() as session:
        second = await service.sync(session)
        await session.commit()

    assert first["created"] == 3
    assert second["created"] == 0, "第二轮不应新增"
    assert second["existing"] == 3

    async with session_scope() as session:
        total = (await session.execute(select(func.count()).select_from(BizRisk))).scalar_one()
    assert total == 3


async def test_handled_risk_is_not_reopened(seeded: None) -> None:
    admin = await _admin()
    async with session_scope() as session:
        await service.sync(session)
        await session.commit()

    risks = await _all_risks()
    target = risks[0]
    async with session_scope() as session:
        await service.handle(session, admin, target.id, status="handled")
        await session.commit()

    async with session_scope() as session:
        await service.sync(session)
        await session.commit()

    async with session_scope() as session:
        refreshed = await session.get(BizRisk, target.id)
        assert refreshed is not None
        assert refreshed.status == "handled", "处置是人的决定，扫描器无权翻回未处置"
        assert refreshed.handled_by == admin.user_id


async def test_disappeared_risk_is_closed(seeded: None) -> None:
    async with session_scope() as session:
        await service.sync(session)
        await session.commit()
    risks = await _all_risks()
    stock_risk = next(risk for risk in risks if risk.source == "stock_low")

    # 把库存补到安全线以上，问题就不存在了
    async with session_scope() as session:
        item = await session.get(Item, stock_risk.biz_id)
        assert item is not None
        item.stock_num = Decimal(item.safety_stock) + Decimal("10")
        await session.commit()

    async with session_scope() as session:
        result = await service.sync(session)
        await session.commit()

    assert result["closed"] == 1
    async with session_scope() as session:
        refreshed = await session.get(BizRisk, stock_risk.id)
        assert refreshed is not None
        assert refreshed.status == "handled", "问题消失后自动收口，不留在待办里"


async def test_payable_overdue_is_scanned(seeded_purchase: None) -> None:
    async with session_scope() as session:
        await service.sync(session)
        await session.commit()

    risks = await _all_risks()
    overdue = [risk for risk in risks if risk.source == "payable_overdue"]
    assert len(overdue) == 1, "种子里有一张逾期 5 天的应付"
    assert overdue[0].level in ("high", "medium")


# ---- 数据范围 ----


async def test_list_only_shows_public_or_own_risks(seeded: None) -> None:
    other_id = await _make_user("risk_other", menu_codes=["workbench:todo"])
    async with session_scope() as session:
        session.add(
            BizRisk(
                source="follow_idle",
                biz_type="crm_customer",
                biz_id=9999,
                level="medium",
                title="别人的客户",
                detail="不该被 sales01 看到",
                owner_user_id=other_id,
                status=RISK_OPEN,
                fingerprint="follow_idle:crm_customer:9999",
            )
        )
        await session.commit()

    sales = await _sales()
    async with session_scope() as session:
        rows, total = await service.list_risks(session, sales)
    assert total == 0, "只有公共风险与自己的风险可见；别人的客户风险不该出现"
    assert rows == []

    admin = await _admin()
    async with session_scope() as session:
        _, admin_total = await service.list_risks(session, admin)
    assert admin_total == 1


async def test_open_count_matches_list(seeded: None) -> None:
    admin = await _admin()
    async with session_scope() as session:
        await service.sync(session)
        await session.commit()
    async with session_scope() as session:
        count = await service.open_count(session, admin)
    assert count == 3


# ---- 接口层 ----


async def test_api_scan_then_handle(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")

    scanned = await client.post("/api/v1/risk/scan", headers=auth_headers(client))
    assert scanned.status_code == 200, scanned.text
    assert scanned.json()["data"]["created"] == 3

    listed = await client.get(
        "/api/v1/risk/list", params={"status": "open"}, headers=auth_headers(client)
    )
    assert listed.status_code == 200, listed.text
    items = listed.json()["data"]["items"]
    assert len(items) == 3
    assert items[0]["source_label"], "文案由后端给，前端不再自己写一套中文"

    handled = await client.post(
        f"/api/v1/risk/{items[0]['id']}/handle",
        json={"status": "handled"},
        headers=auth_headers(client),
    )
    assert handled.status_code == 200, handled.text
    assert handled.json()["data"]["status"] == "handled"

    counted = await client.get("/api/v1/risk/open-count", headers=auth_headers(client))
    assert counted.json()["data"]["open"] == 2


async def test_api_rejects_user_without_todo_menu(client: AsyncClient, seeded: None) -> None:
    await _make_user("risk_norole", menu_codes=["inv:stock"])
    await login(client, "risk_norole")
    response = await client.get("/api/v1/risk/list", headers=auth_headers(client))
    assert response.status_code == 403
