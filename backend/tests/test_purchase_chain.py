"""采购链：从建单到收货款、再到撤销收货。

这是期一的核心门槛——"手动走完 申请→审批→收货→库存+N→生成应付"，
以及"并发收货只入账一次""撤销收货三条件"。

尽量都走真实 HTTP，而不是直接调服务层：路由上的权限、CSRF、事务边界
都算在这条链里，绕过去测等于没测。
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from app.core.db import session_scope
from app.core.menus import Menu
from app.models.finance import Payable, Payment
from app.models.purchase import APPROVAL_PENDING, Item, PurchaseRequest
from httpx import AsyncClient
from sqlalchemy import select
from tests.conftest import auth_headers, login

pytestmark = pytest.mark.db

DEMO = "testtest"


# ------------------------------------------------------------------ 工具


async def _create_request(
    client: AsyncClient,
    *,
    supplier_id: int = 1,
    items: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    payload = {
        "supplier_id": supplier_id,
        "reason": "测试用途",
        "items": items or [{"item_id": 1, "qty": "10"}],
    }
    resp = await client.post(
        "/api/v1/purchase/requests", json=payload, headers=auth_headers(client)
    )
    assert resp.status_code == 200, resp.text
    data: dict[str, object] = resp.json()["data"]
    return data


async def _approved_request(client: AsyncClient, **kwargs: object) -> dict[str, object]:
    request = await _create_request(client, **kwargs)  # type: ignore[arg-type]
    rid = request["id"]
    submit = await client.post(
        f"/api/v1/purchase/requests/{rid}/submit",
        json={"version": request["version"]},
        headers=auth_headers(client),
    )
    assert submit.status_code == 200, submit.text
    version = submit.json()["data"]["version"]
    approve = await client.post(
        f"/api/v1/purchase/requests/{rid}/approve",
        json={"version": version, "comment": "同意"},
        headers=auth_headers(client),
    )
    assert approve.status_code == 200, approve.text
    data: dict[str, object] = approve.json()["data"]
    return data


async def _stock_of(item_id: int) -> Decimal:
    async with session_scope() as session:
        item = await session.get(Item, item_id)
        assert item is not None
        return Decimal(item.stock_num)


async def _payable_of(receipt_id: int) -> Payable:
    async with session_scope() as session:
        payable = (
            await session.execute(select(Payable).where(Payable.source_receipt_id == receipt_id))
        ).scalar_one()
        return payable


# ------------------------------------------------------------------ 主链路


async def test_full_chain_creates_stock_movement_and_payable(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    before_stock = await _stock_of(1)  # IT-001 螺丝
    request = await _approved_request(
        client, items=[{"item_id": 1, "qty": "25", "unit_price": "0.35"}]
    )
    assert request["approval_status"] == "approved"
    assert Decimal(str(request["total_amount"])) == Decimal("8.75")

    receive = await client.post(
        f"/api/v1/purchase/requests/{request['id']}/receive", headers=auth_headers(client)
    )
    assert receive.status_code == 200, receive.text
    receipt = receive.json()["data"]
    assert receipt["status"] == "posted"
    assert receipt["receipt_no"].startswith("RC-")

    # 库存 +25
    assert await _stock_of(1) == before_stock + Decimal("25")

    # 申请变成已收货
    detail = await client.get(
        f"/api/v1/purchase/requests/{request['id']}", headers=auth_headers(client)
    )
    assert detail.json()["data"]["receipt_status"] == "full"

    # 流水的 before/after 对得上
    movements = await client.get(
        "/api/v1/inv/movements", params={"item_id": 1}, headers=auth_headers(client)
    )
    latest = movements.json()["data"]["items"][0]
    assert latest["type"] == "in"
    assert Decimal(str(latest["after_qty"])) - Decimal(str(latest["before_qty"])) == Decimal("25")

    # 应付生成，金额 == 申请金额
    payable = await _payable_of(receipt["id"])
    assert payable.amount == Decimal("8.75")
    assert payable.status == "unpaid"
    assert payable.paid_amount == 0


async def test_total_amount_is_recomputed_by_server(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    request = await _create_request(
        client,
        items=[
            {"item_id": 1, "qty": "3", "unit_price": "1.005"},
            {"item_id": 4, "qty": "2", "unit_price": "12.5"},
        ],
    )
    # 3 × 1.005 = 3.015 → 3.02（四舍五入到分）；2 × 12.5 = 25.00
    assert Decimal(str(request["total_amount"])) == Decimal("28.02")


async def test_numbering_is_unique_across_requests(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    numbers = set()
    for _ in range(3):
        request = await _create_request(client)
        numbers.add(request["no"])
    assert len(numbers) == 3, "发号必须唯一（不能 COUNT(*)+1）"


async def test_duplicate_receive_is_rejected(client: AsyncClient, seeded_purchase: None) -> None:
    await login(client, "buyer01")
    request = await _approved_request(client)
    first = await client.post(
        f"/api/v1/purchase/requests/{request['id']}/receive", headers=auth_headers(client)
    )
    assert first.status_code == 200
    before = await _stock_of(1)
    second = await client.post(
        f"/api/v1/purchase/requests/{request['id']}/receive", headers=auth_headers(client)
    )
    assert second.status_code == 409
    assert await _stock_of(1) == before, "重复收货不能再动库存"


async def test_concurrent_receive_posts_only_once(
    client: AsyncClient, second_client: AsyncClient, seeded_purchase: None
) -> None:
    """两个会话同时点"收货"，只能有一笔入账。

    这是 plan §7 期一门槛点名的一条。拦住的层次有三处：
    行锁（第二个请求等第一个提交后看到 `receipt_status=full`）、
    部分唯一索引 `uq_pr_receipt_posted_request`、
    以及流水上的 `uq_inv_movement_ref_item_type`。
    """
    import asyncio

    await login(client, "buyer01")
    await login(second_client, "buyer01")
    request = await _approved_request(client, items=[{"item_id": 1, "qty": "12"}])
    before = await _stock_of(1)

    headers_a = auth_headers(client)
    headers_b = auth_headers(second_client)
    url = f"/api/v1/purchase/requests/{request['id']}/receive"

    results = await asyncio.gather(
        client.post(url, headers=headers_a),
        second_client.post(url, headers=headers_b),
        return_exceptions=True,
    )
    codes = sorted(r.status_code for r in results if hasattr(r, "status_code"))
    assert codes == [200, 409], f"期望一成一败，实际 {codes}"

    after = await _stock_of(1)
    assert after - before == Decimal("12"), "库存只能加一次"

    async with session_scope() as session:
        payables = (
            (await session.execute(select(Payable).where(Payable.source_receipt_id.is_not(None))))
            .scalars()
            .all()
        )
    assert len(payables) == 3, "历史 2 张 + 本次 1 张，不能多"


# ------------------------------------------------------------------ 状态机


async def test_receive_requires_approved(client: AsyncClient, seeded_purchase: None) -> None:
    await login(client, "buyer01")
    draft = await _create_request(client)
    resp = await client.post(
        f"/api/v1/purchase/requests/{draft['id']}/receive", headers=auth_headers(client)
    )
    assert resp.status_code == 409


async def test_version_conflict_returns_409(client: AsyncClient, seeded_purchase: None) -> None:
    await login(client, "buyer01")
    request = await _create_request(client)
    submit = await client.post(
        f"/api/v1/purchase/requests/{request['id']}/submit",
        json={"version": request["version"]},
        headers=auth_headers(client),
    )
    assert submit.status_code == 200
    # 用了过期的 version
    stale = await client.post(
        f"/api/v1/purchase/requests/{request['id']}/approve",
        json={"version": request["version"], "comment": "同意"},
        headers=auth_headers(client),
    )
    assert stale.status_code == 409


async def test_two_sessions_submit_same_version_only_one_takes_effect(
    client: AsyncClient, second_client: AsyncClient, seeded_purchase: None
) -> None:
    """两个会话拿**同一个 version** 提交同一张草稿，只有一次生效、版本只前进一次。

    **这条不是"真并发"用例，别当它是。** 实测过：把 `get_request(for_update=True)` 的
    `with_for_update()` 摘掉再跑，本用例**照样通过**——在这套 ASGI 测试栈上，两条请求的
    交叠窗口比本地库的提交还短，第二个事务读到的已经是 `pending`，于是被状态检查拦下。
    所以它守的是**结果不变量**（不能两个都成功、版本不能跳两格），不是"并发交错"。

    真并发安全靠的是结构：`get_request(..., for_update=True)` 的 `SELECT ... FOR UPDATE`
    把第二个事务串行化，它重新读到的是提交后的行。这一点只能靠代码指认 + 评审，
    靠这条断言证明不了。为何写不真、后续怎么补，见 `docs/candidates.md`。

    顺带记一笔现状：落败的那一个拿到的是「只有草稿可以提交审批」，不是「单据已变化」。
    因为 `submit_request()` 先判状态、再判版本。两句话都是 409、都成立，
    本期不动业务逻辑，只把行为写进断言。
    """
    import asyncio

    await login(client, "buyer01")
    await login(second_client, "buyer01")
    request = await _create_request(client)
    rid = request["id"]
    version = request["version"]
    url = f"/api/v1/purchase/requests/{rid}/submit"

    results = await asyncio.gather(
        client.post(url, json={"version": version}, headers=auth_headers(client)),
        second_client.post(url, json={"version": version}, headers=auth_headers(second_client)),
        return_exceptions=True,
    )
    codes = sorted(r.status_code for r in results if hasattr(r, "status_code"))
    assert codes == [200, 409], f"期望一成一败，实际 {codes}"

    loser = next(r for r in results if getattr(r, "status_code", None) == 409)
    message = loser.json()["message"]
    assert "草稿" in message or "已变化" in message, message

    async with session_scope() as session:
        row = await session.get(PurchaseRequest, rid)
    assert row is not None
    assert row.approval_status == APPROVAL_PENDING
    assert row.version == 1, "版本只能前进一次；出现 2 说明两边都提交成功了"


async def test_reject_requires_comment_then_reopen(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    request = await _create_request(client)
    await client.post(
        f"/api/v1/purchase/requests/{request['id']}/submit",
        json={"version": request["version"]},
        headers=auth_headers(client),
    )
    version = request["version"] + 1

    no_comment = await client.post(
        f"/api/v1/purchase/requests/{request['id']}/reject",
        json={"version": version},
        headers=auth_headers(client),
    )
    assert no_comment.status_code == 400

    rejected = await client.post(
        f"/api/v1/purchase/requests/{request['id']}/reject",
        json={"version": version, "comment": "价格偏高"},
        headers=auth_headers(client),
    )
    assert rejected.status_code == 200
    assert rejected.json()["data"]["approval_status"] == "rejected"

    reopened = await client.post(
        f"/api/v1/purchase/requests/{request['id']}/reopen",
        json={"version": rejected.json()["data"]["version"]},
        headers=auth_headers(client),
    )
    assert reopened.status_code == 200
    assert reopened.json()["data"]["approval_status"] == "draft"


async def test_receipted_request_cannot_be_deleted_or_cancelled(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    request = await _approved_request(client)
    await client.post(
        f"/api/v1/purchase/requests/{request['id']}/receive", headers=auth_headers(client)
    )
    cancel = await client.post(
        f"/api/v1/purchase/requests/{request['id']}/cancel",
        json={"version": request["version"]},
        headers=auth_headers(client),
    )
    assert cancel.status_code == 409
    delete = await client.delete(
        f"/api/v1/purchase/requests/{request['id']}", headers=auth_headers(client)
    )
    assert delete.status_code == 409


# ------------------------------------------------------------------ 撤销收货


async def test_reverse_receipt_restores_stock_and_voids_payable(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    before = await _stock_of(1)
    request = await _approved_request(client, items=[{"item_id": 1, "qty": "7"}])
    receipt = (
        await client.post(
            f"/api/v1/purchase/requests/{request['id']}/receive", headers=auth_headers(client)
        )
    ).json()["data"]
    assert await _stock_of(1) == before + Decimal("7")

    reverse = await client.post(
        f"/api/v1/purchase/receipts/{receipt['id']}/reverse", headers=auth_headers(client)
    )
    assert reverse.status_code == 200, reverse.text
    assert reverse.json()["data"]["status"] == "reversed"

    assert await _stock_of(1) == before, "撤销后库存要回到收货前"

    payable = await _payable_of(receipt["id"])
    assert payable.status == "void"

    detail = await client.get(
        f"/api/v1/purchase/requests/{request['id']}", headers=auth_headers(client)
    )
    data = detail.json()["data"]
    assert data["receipt_status"] == "none"
    assert data["approval_status"] == "approved", "撤销收货后回到可收货状态"

    # 反向流水也要留下
    movements = await client.get(
        "/api/v1/inv/movements", params={"item_id": 1}, headers=auth_headers(client)
    )
    assert movements.json()["data"]["items"][0]["type"] == "reverse"


async def test_reverse_twice_is_rejected(client: AsyncClient, seeded_purchase: None) -> None:
    await login(client, "buyer01")
    request = await _approved_request(client)
    receipt = (
        await client.post(
            f"/api/v1/purchase/requests/{request['id']}/receive", headers=auth_headers(client)
        )
    ).json()["data"]
    assert (
        await client.post(
            f"/api/v1/purchase/receipts/{receipt['id']}/reverse", headers=auth_headers(client)
        )
    ).status_code == 200
    again = await client.post(
        f"/api/v1/purchase/receipts/{receipt['id']}/reverse", headers=auth_headers(client)
    )
    assert again.status_code == 409


async def test_reverse_blocked_when_payable_partially_paid(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    request = await _approved_request(client)
    receipt = (
        await client.post(
            f"/api/v1/purchase/requests/{request['id']}/receive", headers=auth_headers(client)
        )
    ).json()["data"]

    async with session_scope() as session:
        payable = (
            await session.execute(select(Payable).where(Payable.source_receipt_id == receipt["id"]))
        ).scalar_one()
        payable.paid_amount = Decimal("1.00")
        payable.status = "partially_paid"

    resp = await client.post(
        f"/api/v1/purchase/receipts/{receipt['id']}/reverse", headers=auth_headers(client)
    )
    assert resp.status_code == 409
    assert "贷记" in resp.json()["message"]


async def test_reverse_blocked_when_payment_row_exists(
    client: AsyncClient, seeded_purchase: None
) -> None:
    """`payable.status` 还是 unpaid、`paid_amount` 还是 0，但已存在有效付款记录。

    这正是"只看 status 会漏"的那一条，所以单独立一个用例。
    """
    await login(client, "buyer01")
    request = await _approved_request(client)
    receipt = (
        await client.post(
            f"/api/v1/purchase/requests/{request['id']}/receive", headers=auth_headers(client)
        )
    ).json()["data"]

    async with session_scope() as session:
        payable = (
            await session.execute(select(Payable).where(Payable.source_receipt_id == receipt["id"]))
        ).scalar_one()
        session.add(
            Payment(
                payable_id=payable.id,
                amount=Decimal("0.01"),
                idempotency_key=f"test-{receipt['id']}",
                status="posted",
            )
        )
        # 故意不动 payable 的 status / paid_amount，模拟"状态没同步但钱已经付了"
        await session.commit()

    resp = await client.post(
        f"/api/v1/purchase/receipts/{receipt['id']}/reverse", headers=auth_headers(client)
    )
    assert resp.status_code == 409
    assert "付款记录" in resp.json()["message"]


async def test_reverse_blocked_when_stock_insufficient(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    request = await _approved_request(client, items=[{"item_id": 5, "qty": "2"}])
    receipt = (
        await client.post(
            f"/api/v1/purchase/requests/{request['id']}/receive", headers=auth_headers(client)
        )
    ).json()["data"]

    # 模拟"货已经被别的业务领走"
    async with session_scope() as session:
        item = await session.get(Item, 5)
        assert item is not None
        item.stock_num = Decimal("1")
        await session.commit()

    resp = await client.post(
        f"/api/v1/purchase/receipts/{receipt['id']}/reverse", headers=auth_headers(client)
    )
    assert resp.status_code == 409
    assert "不足以冲销" in resp.json()["message"]


# ------------------------------------------------------------------ 权限


async def test_request_list_is_limited_by_department(
    client: AsyncClient, second_client: AsyncClient, seeded_purchase: None
) -> None:
    # 历史单据属采购部（dept 2），采购员能看到
    await login(client, "buyer01")
    mine = (await client.get("/api/v1/purchase/requests")).json()["data"]
    assert mine["total"] == 2

    # 先确认菜单码这道闸：仓管角色本来没有 purchase:request
    await login(second_client, "wh01")
    assert (await second_client.get("/api/v1/purchase/requests")).status_code == 403

    # 给它补上菜单码，再验数据范围：同样是 200，但一行都看不到
    await login(client, "admin")
    await client.put(
        "/api/v1/org/roles/4",
        json={"menu_codes": [Menu.TODO, Menu.ITEM, Menu.STOCK, Menu.PURCHASE_REQUEST]},
        headers=auth_headers(client),
    )
    await login(second_client, "wh01")
    others = (await second_client.get("/api/v1/purchase/requests")).json()["data"]
    assert others["total"] == 0

    # 连详情都拿不到（404，不泄露存在性）
    resp = await second_client.get("/api/v1/purchase/requests/1")
    assert resp.status_code == 404


async def test_missing_purchase_menu_is_forbidden(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "sales01")  # 销售角色只有 workbench:todo
    resp = await client.get("/api/v1/purchase/requests")
    assert resp.status_code == 403


async def test_sales_cannot_receive(
    client: AsyncClient, second_client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    request = await _approved_request(client)
    await login(second_client, "sales01")
    resp = await second_client.post(
        f"/api/v1/purchase/requests/{request['id']}/receive",
        headers=auth_headers(second_client),
    )
    assert resp.status_code == 403


async def test_wh01_pending_receipts_are_company_wide_with_supplier_name(
    client: AsyncClient, second_client: AsyncClient, seeded_purchase: None
) -> None:
    """仓库收货以 inv:stock 为准：看得见外部门已批准的申请、能收也能撤，名字由接口带。

    wh01 没有 purchase:request / md:supplier，数据范围还是本部门；这条链不能退回
    采购申请列表或供应商主数据接口。`supplier_name` 在所有申请 / 收货返回里都有。
    """
    await login(client, "buyer01")
    request = await _approved_request(client, items=[{"item_id": 1, "qty": "3"}])
    assert request["supplier_name"] == "宁波恒达五金有限公司"

    listed = await client.get("/api/v1/purchase/requests")
    assert listed.status_code == 200
    assert listed.json()["data"]["items"][0]["supplier_name"] == "宁波恒达五金有限公司"
    detail = await client.get(f"/api/v1/purchase/requests/{request['id']}")
    assert detail.json()["data"]["supplier_name"] == "宁波恒达五金有限公司"

    await login(second_client, "wh01")
    # 原采购申请接口仍然对它关着；待收货走单独的 inv:stock 入口
    assert (await second_client.get("/api/v1/purchase/requests")).status_code == 403
    pending = await second_client.get(
        "/api/v1/purchase/receipts/pending", params={"page_size": 100}
    )
    assert pending.status_code == 200, pending.text
    page = pending.json()["data"]
    assert page["total"] == 1
    assert page["items"][0]["id"] == request["id"]
    assert page["items"][0]["supplier_name"] == "宁波恒达五金有限公司"
    assert [line["item_id"] for line in page["items"][0]["items"]] == [1]

    before = await _stock_of(1)
    received = await second_client.post(
        f"/api/v1/purchase/requests/{request['id']}/receive",
        headers=auth_headers(second_client),
    )
    assert received.status_code == 200, received.text
    receipt = received.json()["data"]
    assert receipt["supplier_name"] == "宁波恒达五金有限公司"
    assert await _stock_of(1) == before + Decimal("3")

    receipts = await second_client.get("/api/v1/purchase/receipts", params={"page_size": 100})
    assert receipts.status_code == 200
    assert receipts.json()["data"]["items"][0]["supplier_name"] == "宁波恒达五金有限公司"
    receipt_detail = await second_client.get(f"/api/v1/purchase/receipts/{receipt['id']}")
    assert receipt_detail.json()["data"]["supplier_name"] == "宁波恒达五金有限公司"
    after_receive = await second_client.get(
        "/api/v1/purchase/receipts/pending", params={"page_size": 100}
    )
    assert after_receive.json()["data"]["total"] == 0

    reversed_receipt = await second_client.post(
        f"/api/v1/purchase/receipts/{receipt['id']}/reverse",
        headers=auth_headers(second_client),
    )
    assert reversed_receipt.status_code == 200, reversed_receipt.text
    assert reversed_receipt.json()["data"]["supplier_name"] == "宁波恒达五金有限公司"
    assert await _stock_of(1) == before
    after_reverse = await second_client.get(
        "/api/v1/purchase/receipts/pending", params={"page_size": 100}
    )
    assert after_reverse.json()["data"]["total"] == 1


async def test_pending_receipts_requires_stock_menu(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "sales01")
    resp = await client.get("/api/v1/purchase/receipts/pending")
    assert resp.status_code == 403
