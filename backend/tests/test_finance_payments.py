"""付款：幂等、超额、状态流转、与撤销收货的互斥。

门槛对应 plan §4.1 / §7 3B：
- 同一 `idempotency_key` 重复提交**只入账一次**（网络重试、用户连点都走这条）；
- 付款金额不得超过未付余额，也不接受客户端自己算的 `paid_amount`；
- 付满自动 `paid`，付一部分 `partially_paid`；
- **付过款的收货单不能再撤销**（撤销三条件之一就是"不存在已生效的 fin_payment"）；
- 没有 `fin:payable` 菜单码的人一律 403。

都走真实 HTTP：路由依赖、CSRF、事务边界都算在被测范围内。
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from app.core.db import session_scope
from app.models.finance import Payable, Payment
from httpx import AsyncClient
from sqlalchemy import func, select
from tests.conftest import auth_headers, login

pytestmark = pytest.mark.db


async def _approved(client: AsyncClient, *, qty: str = "100") -> dict[str, object]:
    resp = await client.post(
        "/api/v1/purchase/requests",
        json={
            "supplier_id": 1,
            "reason": "付款测试",
            "items": [{"item_id": 1, "qty": qty}],
        },
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text
    request = resp.json()["data"]
    rid = request["id"]
    submit = await client.post(
        f"/api/v1/purchase/requests/{rid}/submit",
        json={"version": request["version"]},
        headers=auth_headers(client),
    )
    assert submit.status_code == 200, submit.text
    approve = await client.post(
        f"/api/v1/purchase/requests/{rid}/approve",
        json={"version": submit.json()["data"]["version"], "comment": "同意"},
        headers=auth_headers(client),
    )
    assert approve.status_code == 200, approve.text
    data: dict[str, object] = approve.json()["data"]
    return data


async def _received_payable(client: AsyncClient) -> tuple[int, int]:
    """建单→审批→收货，返回（receipt_id, payable_id）。"""
    request = await _approved(client)
    receive = await client.post(
        f"/api/v1/purchase/requests/{request['id']}/receive", headers=auth_headers(client)
    )
    assert receive.status_code == 200, receive.text
    receipt_id = int(receive.json()["data"]["id"])

    async with session_scope() as session:
        payable = (
            await session.execute(select(Payable).where(Payable.source_receipt_id == receipt_id))
        ).scalar_one()
        return receipt_id, payable.id


async def _payable(payable_id: int) -> Payable:
    async with session_scope() as session:
        row = await session.get(Payable, payable_id)
        assert row is not None
        return row


async def _payment_count(payable_id: int) -> int:
    async with session_scope() as session:
        count = (
            await session.execute(
                select(func.count()).select_from(Payment).where(Payment.payable_id == payable_id)
            )
        ).scalar_one()
        return int(count or 0)


async def _pay(
    client: AsyncClient, payable_id: int, *, amount: str, key: str
) -> tuple[int, dict[str, object]]:
    resp = await client.post(
        f"/api/v1/fin/payables/{payable_id}/payments",
        json={"amount": amount, "idempotency_key": key},
        headers=auth_headers(client),
    )
    return resp.status_code, resp.json()


# ------------------------------------------------------------------ 状态流转


async def test_partial_then_full_payment(client: AsyncClient, seeded_purchase: None) -> None:
    await login(client, "admin")
    _, payable_id = await _received_payable(client)
    payable = await _payable(payable_id)
    assert payable.amount == Decimal("35.00")
    assert payable.status == "unpaid"

    code, body = await _pay(client, payable_id, amount="10.00", key="pay-partial-0001")
    assert code == 200, body
    data = body["data"]
    assert data["payable_status"] == "partially_paid"
    assert Decimal(str(data["paid_amount"])) == Decimal("10.00")
    assert Decimal(str(data["outstanding"])) == Decimal("25.00")
    assert data["replayed"] is False

    code, body = await _pay(client, payable_id, amount="25.00", key="pay-final-0001")
    assert code == 200, body
    data = body["data"]
    assert data["payable_status"] == "paid"
    assert Decimal(str(data["outstanding"])) == Decimal("0.00")

    payable = await _payable(payable_id)
    assert payable.paid_amount == Decimal("35.00")
    assert await _payment_count(payable_id) == 2


async def test_overpay_is_rejected_and_nothing_changes(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "admin")
    _, payable_id = await _received_payable(client)

    code, body = await _pay(client, payable_id, amount="35.01", key="pay-overpay-0001")
    assert code == 400, body
    assert "未付余额" in body["message"]

    payable = await _payable(payable_id)
    assert payable.paid_amount == Decimal("0.00")
    assert payable.status == "unpaid"
    assert await _payment_count(payable_id) == 0


async def test_amount_must_be_positive(client: AsyncClient, seeded_purchase: None) -> None:
    await login(client, "admin")
    _, payable_id = await _received_payable(client)
    code, body = await _pay(client, payable_id, amount="0", key="pay-zero-0001")
    assert code == 422, body


# ------------------------------------------------------------------ 幂等


async def test_same_key_posts_only_once(client: AsyncClient, seeded_purchase: None) -> None:
    await login(client, "admin")
    _, payable_id = await _received_payable(client)

    first_code, first = await _pay(client, payable_id, amount="10.00", key="pay-idem-0001")
    assert first_code == 200, first
    assert first["data"]["replayed"] is False

    # 网络重试：同一个 key 再来两次
    for _ in range(2):
        code, body = await _pay(client, payable_id, amount="10.00", key="pay-idem-0001")
        assert code == 200, body
        assert body["data"]["replayed"] is True
        assert body["data"]["payment"]["id"] == first["data"]["payment"]["id"]

    payable = await _payable(payable_id)
    assert payable.paid_amount == Decimal("10.00")  # 只加了一次
    assert await _payment_count(payable_id) == 1


async def test_same_key_different_amount_conflicts(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "admin")
    _, payable_id = await _received_payable(client)

    code, _ = await _pay(client, payable_id, amount="10.00", key="pay-reuse-0001")
    assert code == 200

    code, body = await _pay(client, payable_id, amount="20.00", key="pay-reuse-0001")
    assert code == 409, body
    assert "幂等键" in body["message"]

    payable = await _payable(payable_id)
    assert payable.paid_amount == Decimal("10.00")


# ------------------------------------------------------------------ 与撤销收货互斥


async def test_paid_payable_blocks_receipt_reverse(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "admin")
    receipt_id, payable_id = await _received_payable(client)

    code, _ = await _pay(client, payable_id, amount="5.00", key="pay-blocks-reverse-01")
    assert code == 200

    reverse = await client.post(
        f"/api/v1/purchase/receipts/{receipt_id}/reverse", headers=auth_headers(client)
    )
    assert reverse.status_code == 409, reverse.text

    payable = await _payable(payable_id)
    assert payable.status == "partially_paid"  # 没被 void


async def test_void_payable_cannot_be_paid(client: AsyncClient, seeded_purchase: None) -> None:
    await login(client, "admin")
    receipt_id, payable_id = await _received_payable(client)

    reverse = await client.post(
        f"/api/v1/purchase/receipts/{receipt_id}/reverse", headers=auth_headers(client)
    )
    assert reverse.status_code == 200, reverse.text

    code, body = await _pay(client, payable_id, amount="1.00", key="pay-void-0001")
    assert code == 409, body
    assert "作废" in body["message"]


# ------------------------------------------------------------------ 权限


async def test_pay_requires_payable_menu(client: AsyncClient, seeded_purchase: None) -> None:
    await login(client, "admin")
    _, payable_id = await _received_payable(client)

    await login(client, "sales01")  # 只有 workbench:todo
    resp = await client.post(
        f"/api/v1/fin/payables/{payable_id}/payments",
        json={"amount": "1.00", "idempotency_key": "pay-forbidden-0001"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 403, resp.text
    assert await _payment_count(payable_id) == 0


async def test_payment_list_shows_records(client: AsyncClient, seeded_purchase: None) -> None:
    await login(client, "admin")
    _, payable_id = await _received_payable(client)
    await _pay(client, payable_id, amount="6.00", key="pay-list-0001")

    resp = await client.get(
        f"/api/v1/fin/payables/{payable_id}/payments", headers=auth_headers(client)
    )
    assert resp.status_code == 200, resp.text
    rows = resp.json()["data"]
    assert len(rows) == 1
    assert Decimal(str(rows[0]["amount"])) == Decimal("6.00")
    assert rows[0]["status"] == "posted"
