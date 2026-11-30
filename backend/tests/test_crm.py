"""CRM 测试：公海认领 / 释放 / 回收、跟进、日报、权限。

重点在**并发与规则**，不在 CRUD：认领是"先到先得"、回收要认闲置时间、
释放只能放自己的；这三条错一个，演示时就会看到"两个销售抢同一个客户都成功"那种事。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from app.core.db import session_scope
from app.core.principal import Principal
from app.models.base import DATA_SCOPE_ALL, DATA_SCOPE_SELF
from app.models.crm import CrmCustomer, CrmDailyReport
from app.models.org import User
from app.services import crm as service
from app.services.crm import RECYCLE_LOCK_KEY
from httpx import AsyncClient
from sqlalchemy import select, text
from tests.conftest import auth_headers, login

pytestmark = pytest.mark.db

SALES_PHONES = ("13800000001", "13800000002")


async def _principal(username: str, *, data_scope: int) -> Principal:
    async with session_scope() as session:
        user = (
            await session.execute(select(User).where(User.username == username))
        ).scalar_one()
        return Principal(
            user_id=user.id,
            username=user.username,
            real_name=user.real_name,
            dept_id=user.dept_id,
            is_super=False,
            data_scope=data_scope,
        )


async def _sales() -> Principal:
    return await _principal("sales01", data_scope=DATA_SCOPE_SELF)


async def _admin() -> Principal:
    principal = await _principal("admin", data_scope=DATA_SCOPE_ALL)
    return Principal(
        user_id=principal.user_id,
        username=principal.username,
        real_name=principal.real_name,
        dept_id=principal.dept_id,
        is_super=True,
        data_scope=DATA_SCOPE_ALL,
    )


async def _ids(*, public: bool) -> list[int]:
    async with session_scope() as session:
        rows = (
            await session.execute(
                select(CrmCustomer.id)
                .where(CrmCustomer.is_public.is_(public))
                .order_by(CrmCustomer.id)
            )
        ).scalars()
        return list(rows)


# ---- 种子数据 ----


async def test_seed_has_two_private_and_two_public(seeded: None) -> None:
    async with session_scope() as session:
        rows = (await session.execute(select(CrmCustomer))).scalars().all()
    assert len(rows) == 4
    assert sum(1 for row in rows if row.is_public) == 2


# ---- 数据范围 ----


async def test_self_scope_only_sees_own_customers(seeded: None) -> None:
    sales = await _sales()
    async with session_scope() as session:
        rows, total = await service.list_customers(session, sales, is_public=False)
    assert total == 2
    assert all(row.owner_user_id == sales.user_id for row in rows)


async def test_admin_sees_everything(seeded: None) -> None:
    admin = await _admin()
    async with session_scope() as session:
        _, private_total = await service.list_customers(session, admin, is_public=False)
        _, public_total = await service.list_customers(session, admin, is_public=True)
    assert (private_total, public_total) == (2, 2)


async def test_public_pool_is_visible_to_everyone(seeded: None) -> None:
    sales = await _sales()
    async with session_scope() as session:
        _, total = await service.list_customers(session, sales, is_public=True)
    assert total == 2


# ---- 公海：认领 / 释放 / 回收 ----


async def test_claim_is_first_come_first_served(seeded: None) -> None:
    sales = await _sales()
    admin = await _admin()
    target = (await _ids(public=True))[0]

    async with session_scope() as session:
        assert await service.claim(session, sales, [target]) == (1, 0)
    # 第二个人再来抢，不该报错，而是"没抢到"
    async with session_scope() as session:
        assert await service.claim(session, admin, [target]) == (0, 1)

    async with session_scope() as session:
        customer = await session.get(CrmCustomer, target)
        assert customer is not None
        assert customer.owner_user_id == sales.user_id
        assert customer.is_public is False


async def test_release_only_allowed_on_own_customers(seeded: None) -> None:
    sales = await _sales()
    admin = await _admin()

    async with session_scope() as session:
        other = await service.create_customer(session, admin, customer_name="管理员的客户")
        other_id = other.id

    async with session_scope() as session:
        assert await service.release_to_public(session, sales, [other_id]) == 0, "不能放别人的客户"
    async with session_scope() as session:
        assert await service.release_to_public(session, admin, [other_id]) == 1


async def test_recycle_moves_only_idle_customers(seeded: None) -> None:
    # 李娜 40 天没跟进，张伟 2 天前刚跟过
    async with session_scope() as session:
        assert await service.recycle_idle_customers(session, days=30) == 1

    async with session_scope() as session:
        rows = (
            await session.execute(
                select(CrmCustomer).where(CrmCustomer.phone.in_(SALES_PHONES))
            )
        ).scalars()
        by_phone = {row.phone: row for row in rows}

    assert by_phone["13800000002"].is_public is True, "40 天没跟进的应回公海"
    assert by_phone["13800000002"].owner_user_id is None
    assert by_phone["13800000001"].is_public is False, "2 天前刚跟过的不该动"


async def test_recycle_window_is_configurable(seeded: None) -> None:
    async with session_scope() as session:
        assert await service.recycle_idle_customers(session, days=365) == 0


async def test_recycle_skips_when_lock_is_held(seeded: None) -> None:
    """多进程同时到点时只有一个能跑（plan §7 把"定时任务重复执行"列为风险）。"""
    async with session_scope() as holder:
        await holder.execute(text("SELECT pg_advisory_lock(:k)"), {"k": RECYCLE_LOCK_KEY})
        async with session_scope() as other:
            assert await service.recycle_idle_customers(other, days=30) == -1
        await holder.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": RECYCLE_LOCK_KEY})


# ---- 跟进 ----


async def test_follow_updates_customer_times(seeded: None) -> None:
    sales = await _sales()
    customer_id = (await _ids(public=False))[0]
    next_time = datetime.now(UTC) + timedelta(days=3)

    async with session_scope() as session:
        follow = await service.add_follow(
            session,
            sales,
            customer_id,
            follow_type="phone",
            content="电话确认下季度用量",
            next_follow_time=next_time,
        )
        assert follow.id is not None

    async with session_scope() as session:
        customer = await session.get(CrmCustomer, customer_id)
        assert customer is not None
        assert customer.last_follow_time is not None
        assert customer.contact_time is not None
        assert customer.next_follow_time is not None


async def test_follow_rejected_on_public_customer(seeded: None) -> None:
    sales = await _sales()
    target = (await _ids(public=True))[0]
    with pytest.raises(Exception, match="公海"):
        async with session_scope() as session:
            await service.add_follow(
                session, sales, target, follow_type="phone", content="还没认领就想跟进"
            )


# ---- 日报 ----


async def test_daily_report_upserts_one_row_per_day(seeded: None) -> None:
    sales = await _sales()
    async with session_scope() as session:
        await service.save_daily(session, sales, call_cnt=5, experience="第一次")
    async with session_scope() as session:
        await service.save_daily(session, sales, call_cnt=8, experience="第二次")

    async with session_scope() as session:
        rows = (
            await session.execute(
                select(CrmDailyReport).where(CrmDailyReport.user_id == sales.user_id)
            )
        ).scalars()
        saved = list(rows)
    assert len(saved) == 1, "一天一条，重复保存应当覆盖"
    assert saved[0].call_cnt == 8
    assert saved[0].experience == "第二次"


async def test_daily_report_is_per_user(seeded: None) -> None:
    sales = await _sales()
    admin = await _admin()
    async with session_scope() as session:
        await service.save_daily(session, sales, call_cnt=3)
    async with session_scope() as session:
        assert await service.get_daily(session, admin) is None, "看不到别人的日报"


# ---- 接口层 ----


async def test_api_rejects_user_without_crm_menu(client: AsyncClient, seeded: None) -> None:
    await login(client, "buyer01")  # 采购角色没有 crm:* 菜单码
    response = await client.get("/api/v1/crm/customers", headers=auth_headers(client))
    assert response.status_code == 403


async def test_api_claim_flow(client: AsyncClient, seeded: None) -> None:
    await login(client, "sales01")
    headers = auth_headers(client)

    listing = await client.get(
        "/api/v1/crm/customers", params={"is_public": True}, headers=headers
    )
    assert listing.status_code == 200, listing.text
    items = listing.json()["data"]["items"]
    assert len(items) == 2
    target = items[0]["id"]

    claimed = await client.post(
        "/api/v1/crm/customers/claim", json={"ids": [target]}, headers=headers
    )
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["data"] == {"claimed": 1, "skipped": 0}

    mine = await client.get("/api/v1/crm/customers", headers=headers)
    assert target in [item["id"] for item in mine.json()["data"]["items"]]


async def test_api_daily_roundtrip(client: AsyncClient, seeded: None) -> None:
    await login(client, "sales01")
    headers = auth_headers(client)

    saved = await client.put(
        "/api/v1/crm/daily",
        json={"call_cnt": 12, "wechat_add_cnt": 3, "experience": "今天打了 12 个电话"},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text

    fetched = await client.get("/api/v1/crm/daily", headers=headers)
    payload = fetched.json()["data"]
    assert payload["report"]["call_cnt"] == 12
    assert payload["report"]["experience"] == "今天打了 12 个电话"
