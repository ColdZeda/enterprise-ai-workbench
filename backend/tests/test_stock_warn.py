"""库存预警台账（4C-1）。

守四件事：
1. 扫描是**幂等**的：同样的库存扫两次不会造两行；
2. 阈值 = `安全库存 × sys_config.stock.warn_ratio`，改系数**下一次扫描**就生效
   （4A 那条「预留」配置在这里接通）；
3. 库存回到线上**自动收口**，`closed_at` 留痕，历史行不删；
4. `/inv/low-stock` 与台账**同一个口径**——两个页面不能各说各的。
"""

from __future__ import annotations

from app.core.db import session_scope
from app.models.inventory import WARN_CLOSED, StockWarn
from httpx import AsyncClient
from sqlalchemy import select
from tests.conftest import csrf_token, login

AUTH = "X-CSRF-Token"


async def _scan(client: AsyncClient) -> dict:
    resp = await client.post("/api/v1/inv/stock-warns/scan", headers={AUTH: csrf_token(client)})
    assert resp.status_code == 200, resp.text
    data: dict = resp.json()["data"]
    return data


async def _warns() -> list[StockWarn]:
    async with session_scope() as session:
        return list(
            (await session.execute(select(StockWarn).order_by(StockWarn.id))).scalars().all()
        )


async def test_scan_opens_rows_for_low_items(client: AsyncClient, seeded: None) -> None:
    """种子里有 2 个低于安全库存（IT-002 90/100、IT-003 30/50）。"""
    await login(client, "admin")
    result = await _scan(client)
    assert result == {"created": 2, "updated": 0, "closed": 0, "open": 2}

    resp = await client.get("/api/v1/inv/stock-warns", params={"status": "open"})
    assert resp.status_code == 200, resp.text
    items = resp.json()["data"]["items"]
    assert [row["item_code"] for row in items] == ["IT-002", "IT-003"]
    # 缺口大的排前面：IT-003 缺 20，IT-002 缺 10
    assert items[0]["gap_qty"].startswith("20")
    assert items[0]["level"] in {"warn", "critical"}
    assert items[0]["status_label"] == "进行中"


async def test_scan_twice_is_idempotent(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    await _scan(client)
    again = await _scan(client)
    assert again == {"created": 0, "updated": 2, "closed": 0, "open": 2}
    assert len(await _warns()) == 2


async def test_ratio_from_config_drives_the_threshold(client: AsyncClient, seeded: None) -> None:
    """系数调到 0.5：两个物料都不算低了 → 上一轮开的两条自动收口。

    这条用例是 4A「预留配置」的兑现：`stock.warn_ratio` 以前改了没反应，现在真被读。
    """
    await login(client, "admin")
    await _scan(client)

    resp = await client.put(
        "/api/v1/settings/configs",
        json={"items": [{"config_key": "stock.warn_ratio", "config_value": "0.5"}]},
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 200, resp.text

    result = await _scan(client)
    assert result == {"created": 0, "updated": 0, "closed": 2, "open": 0}

    rows = await _warns()
    assert {row.status for row in rows} == {WARN_CLOSED}
    assert all(row.closed_at is not None for row in rows)


async def test_low_stock_endpoint_uses_same_threshold(client: AsyncClient, seeded: None) -> None:
    """现算的 `/low-stock` 与台账必须同口径，否则工作台与库存页对不上。"""
    await login(client, "admin")
    await _scan(client)
    low = await client.get("/api/v1/inv/low-stock")
    ledger = await client.get("/api/v1/inv/stock-warns", params={"status": "open"})
    assert {row["code"] for row in low.json()["data"]} == {
        row["item_code"] for row in ledger.json()["data"]["items"]
    }

    # 系数改成 2.0：范围放大，两边一起变大
    await client.put(
        "/api/v1/settings/configs",
        json={"items": [{"config_key": "stock.warn_ratio", "config_value": "2.0"}]},
        headers={AUTH: csrf_token(client)},
    )
    await _scan(client)
    low2 = await client.get("/api/v1/inv/low-stock")
    ledger2 = await client.get("/api/v1/inv/stock-warns", params={"status": "open"})
    assert len(low2.json()["data"]) == ledger2.json()["data"]["total"]
    assert len(low2.json()["data"]) >= 2


async def test_warn_endpoints_need_their_own_menu(client: AsyncClient, seeded: None) -> None:
    """`sales01` 没有 `inv:warn`：扫和看都 403。"""
    await login(client, "sales01")
    assert (await client.get("/api/v1/inv/stock-warns")).status_code == 403
    assert (
        await client.post("/api/v1/inv/stock-warns/scan", headers={AUTH: csrf_token(client)})
    ).status_code == 403


async def test_scan_is_audited(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    await _scan(client)
    async with session_scope() as session:
        from app.models.system import OperLog

        rows = list(
            (await session.execute(select(OperLog).where(OperLog.action == "scan_stock_warn")))
            .scalars()
            .all()
        )
    assert len(rows) == 1
    assert "新增 2" in (rows[0].detail or "")
    assert rows[0].module == "inv"
