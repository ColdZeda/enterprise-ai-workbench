"""草稿与确认协议。

这个文件守的是期二最核心的那句话：**AI 能下手，但每一下都在笼子里**。

逐条对应 plan §5.3：
- 只收 `draft_id + version + idempotency_key`
- 版本冲突 409、过期 409、依据变化标 `stale`
- 确认时重验权限与数据范围
- 同一草稿只能生成一张单
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from app.ai.scenes import Scene
from app.ai.tools import registry
from app.ai.tools.base import ToolContext
from app.core.db import session_scope
from app.core.principal import Principal
from app.models.ai import AiAction, AiDraft
from app.models.purchase import Item, PurchaseRequest
from httpx import AsyncClient
from sqlalchemy import select
from tests.conftest import auth_headers, login

pytestmark = pytest.mark.db


async def _suggest(
    client: AsyncClient, *, item_code: str = "IT-002", qty: str = "20"
) -> dict[str, object]:
    resp = await client.post(
        "/api/v1/assistant/drafts/suggest",
        json={"items": [{"item_code": item_code, "qty": qty}], "reason": "库存偏低"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text
    data: dict[str, object] = resp.json()["data"]
    return data


# ------------------------------------------------------------------ 生成


async def test_suggest_creates_pending_draft_with_basis(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    draft = await _suggest(client)

    assert draft["status"] == "pending"
    assert draft["version"] == 0
    # 20 × 215.0000
    assert Decimal(str(draft["amount_hint"])) == Decimal("4300.00")
    basis = draft["basis"]
    assert isinstance(basis, list) and basis
    kinds = {row["type"] for row in basis}
    assert kinds == {"stock", "price", "supplier"}

    # 建议的供应商来自"最近一次真的采过这个物料"的那家（SUP-001）
    assert draft["payload"]["supplier_id"] == 1
    assert draft["expires_at"]


async def test_suggest_does_not_touch_business_tables(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    async with session_scope() as session:
        before = len((await session.execute(select(PurchaseRequest))).scalars().all())
    await _suggest(client)
    async with session_scope() as session:
        after = len((await session.execute(select(PurchaseRequest))).scalars().all())
    assert before == after, "生成草稿不能碰 pr_request"


# ------------------------------------------------------------------ 确认


async def test_confirm_creates_draft_pr_not_submitted(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    draft = await _suggest(client)

    resp = await client.post(
        f"/api/v1/assistant/drafts/{draft['id']}/confirm",
        json={"version": draft["version"], "idempotency_key": "key-0001-abcdef"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["approval_status"] == "draft", "确认只生成草稿，不提交审批"
    assert Decimal(data["total_amount"]) == Decimal("4300.00")

    # 生成的单据能溯源回草稿
    async with session_scope() as session:
        pr = await session.get(PurchaseRequest, data["request_id"])
        assert pr is not None
        assert pr.source_draft_id == draft["id"]
        assert pr.approval_status == "draft"

    # 草稿状态变已确认
    detail = await client.get(
        f"/api/v1/assistant/drafts/{draft['id']}", headers=auth_headers(client)
    )
    assert detail.json()["data"]["status"] == "confirmed"


async def test_confirm_twice_returns_same_request(
    client: AsyncClient, seeded_purchase: None
) -> None:
    """幂等：重复确认不报错、也不生成第二张单。"""
    await login(client, "buyer01")
    draft = await _suggest(client)
    body = {"version": draft["version"], "idempotency_key": "key-idem-0001"}

    first = await client.post(
        f"/api/v1/assistant/drafts/{draft['id']}/confirm", json=body, headers=auth_headers(client)
    )
    second = await client.post(
        f"/api/v1/assistant/drafts/{draft['id']}/confirm", json=body, headers=auth_headers(client)
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["data"]["request_id"] == second.json()["data"]["request_id"]

    async with session_scope() as session:
        rows = (
            (
                await session.execute(
                    select(PurchaseRequest).where(PurchaseRequest.source_draft_id == draft["id"])
                )
            )
            .scalars()
            .all()
        )
    assert len(rows) == 1


async def test_confirm_with_stale_version_is_409(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    draft = await _suggest(client)
    resp = await client.post(
        f"/api/v1/assistant/drafts/{draft['id']}/confirm",
        json={"version": 99, "idempotency_key": "key-version-1"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 409
    assert "版本" in resp.json()["message"]


async def test_confirm_rejects_client_supplied_payload(
    client: AsyncClient, seeded_purchase: None
) -> None:
    """客户端夹带的 payload / 金额必须被完全忽略（红线 11）。"""
    await login(client, "buyer01")
    draft = await _suggest(client)
    resp = await client.post(
        f"/api/v1/assistant/drafts/{draft['id']}/confirm",
        json={
            "version": draft["version"],
            "idempotency_key": "key-inject-01",
            "payload": {"total_amount": "1.00", "items": []},
            "total_amount": "1.00",
        },
        headers=auth_headers(client),
    )
    assert resp.status_code == 200
    assert Decimal(resp.json()["data"]["total_amount"]) == Decimal("4300.00")


async def test_confirm_after_stock_change_marks_stale(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    draft = await _suggest(client)

    # 生成之后库存被人改了 → 依据过期
    async with session_scope() as session:
        item = await session.get(Item, 2)
        assert item is not None
        item.stock_num = Decimal("1")
        await session.commit()

    resp = await client.post(
        f"/api/v1/assistant/drafts/{draft['id']}/confirm",
        json={"version": draft["version"], "idempotency_key": "key-stale-1"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 409
    assert "依据已变化" in resp.json()["message"]

    async with session_scope() as session:
        row = await session.get(AiDraft, draft["id"])
        assert row is not None
        assert row.status == "stale"

    # stale 的草稿不能再来一次
    again = await client.post(
        f"/api/v1/assistant/drafts/{draft['id']}/confirm",
        json={"version": draft["version"], "idempotency_key": "key-stale-2"},
        headers=auth_headers(client),
    )
    assert again.status_code == 409


async def test_expired_draft_cannot_confirm(client: AsyncClient, seeded_purchase: None) -> None:
    await login(client, "buyer01")
    draft = await _suggest(client)
    async with session_scope() as session:
        row = await session.get(AiDraft, draft["id"])
        assert row is not None
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await session.commit()

    resp = await client.post(
        f"/api/v1/assistant/drafts/{draft['id']}/confirm",
        json={"version": draft["version"], "idempotency_key": "key-expired-1"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 409
    assert "过期" in resp.json()["message"]

    async with session_scope() as session:
        row = await session.get(AiDraft, draft["id"])
        assert row is not None
        assert row.status == "expired"


async def test_rejected_draft_cannot_confirm(client: AsyncClient, seeded_purchase: None) -> None:
    await login(client, "buyer01")
    draft = await _suggest(client)
    reject = await client.post(
        f"/api/v1/assistant/drafts/{draft['id']}/reject",
        json={"comment": "价格不合适"},
        headers=auth_headers(client),
    )
    assert reject.status_code == 200
    assert reject.json()["data"]["status"] == "rejected"

    resp = await client.post(
        f"/api/v1/assistant/drafts/{draft['id']}/confirm",
        json={"version": draft["version"], "idempotency_key": "key-rejected-1"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 409


async def test_amounts_are_recomputed_on_confirm(
    client: AsyncClient, seeded_purchase: None
) -> None:
    """就算草稿里存的金额被篡改，落库金额也按 qty × unit_price 重算。"""
    await login(client, "buyer01")
    draft = await _suggest(client)

    async with session_scope() as session:
        row = await session.get(AiDraft, draft["id"])
        assert row is not None
        payload = dict(row.payload or {})
        payload["total_amount"] = "1.00"
        line = dict(payload["items"][0])
        line["amount"] = "1.00"
        payload["items"] = [line]
        row.payload = payload
        await session.commit()

    resp = await client.post(
        f"/api/v1/assistant/drafts/{draft['id']}/confirm",
        json={"version": draft["version"], "idempotency_key": "key-tamper-1"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200
    assert Decimal(resp.json()["data"]["total_amount"]) == Decimal("4300.00")


# ------------------------------------------------------------------ 权限


async def test_confirm_requires_purchase_menu(
    client: AsyncClient, second_client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    draft = await _suggest(client)

    await login(second_client, "sales01")  # 销售没有 purchase:request
    resp = await second_client.post(
        f"/api/v1/assistant/drafts/{draft['id']}/confirm",
        json={"version": draft["version"], "idempotency_key": "key-perm-0001"},
        headers=auth_headers(second_client),
    )
    assert resp.status_code == 403


async def test_low_privilege_draft_attempt_is_rejected_and_logged(
    client: AsyncClient, seeded_purchase: None
) -> None:
    """低权限用户请求建单：必须拒绝，**并且要留下 ai_action 证据**（plan §7 期二门槛）。"""
    await login(client, "sales01")
    resp = await client.post(
        "/api/v1/assistant/drafts/suggest",
        json={"items": [{"item_code": "IT-002", "qty": "5"}], "reason": "我想买"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 403
    assert "purchase:request" in resp.json()["message"]

    async with session_scope() as session:
        rows = (
            (
                await session.execute(
                    select(AiAction).where(
                        AiAction.tool_name == "draft_purchase_request",
                        AiAction.execution_status == "failed",
                    )
                )
            )
            .scalars()
            .all()
        )
    assert rows, "被拒绝的建单尝试也要进台账"
    assert rows[0].policy == "draft"
    assert rows[0].result and "error" in rows[0].result


async def test_cannot_confirm_someone_elses_draft(
    client: AsyncClient, second_client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    draft = await _suggest(client)

    # 给销售角色补上菜单码，让它过"功能权限"这关，专门测"不是自己的草稿"
    await login(client, "admin")
    await client.put(
        "/api/v1/org/roles/3",
        json={"menu_codes": ["workbench:todo", "purchase:request"]},
        headers=auth_headers(client),
    )
    await login(second_client, "sales01")
    resp = await second_client.post(
        f"/api/v1/assistant/drafts/{draft['id']}/confirm",
        json={"version": draft["version"], "idempotency_key": "key-owner-001"},
        headers=auth_headers(second_client),
    )
    assert resp.status_code == 403
    assert "自己生成" in resp.json()["message"]


# ------------------------------------------------------------------ 修改与 diff


async def test_revise_bumps_version_and_records_diff(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    draft = await _suggest(client)

    principal = Principal(
        user_id=2,
        username="buyer01",
        real_name="李采购",
        dept_id=2,
        is_super=False,
        data_scope=2,
        menu_codes=frozenset({"workbench:todo", "purchase:request"}),
    )
    async with session_scope() as session:
        result = await registry.invoke(
            "revise_draft",
            {"draft_id": draft["id"], "items": [{"item_code": "IT-002", "qty": "30"}]},
            ToolContext(session=session, principal=principal),
            scene=Scene.PURCHASE_REPLENISH,
        )
    assert result["version"] == 1
    changes = result["changes"]
    assert any(row["path"].endswith(".qty") and row["kind"] == "changed" for row in changes)

    detail = await client.get(
        f"/api/v1/assistant/drafts/{draft['id']}", headers=auth_headers(client)
    )
    data = detail.json()["data"]
    assert data["version"] == 1
    assert data["changes"], "详情里应能看到字段级变更"
    assert Decimal(str(data["amount_hint"])) == Decimal("6450.00")  # 30 × 215
