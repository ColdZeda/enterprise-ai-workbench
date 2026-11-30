"""智能体搭建（4B）的用例。

守四件事：
1. 工具清单**只来自服务端白名单**（`Scene.AGENT_BUILD`），库里写什么名字都变不出新工具；
2. 高级形态是**固定链**（有序清单），不是 DAG：没有分支、失败就停；
3. 试跑落 `agent_exec_record.steps`，每步的工具/参数/耗时/摘要都要有；
4. `agent:build` 与 `agent:record` 是两个码，谁也不替谁开门。
"""

from __future__ import annotations

import pytest
from app.core.db import session_scope
from app.core.ids import join_list
from app.core.menus import Menu
from app.core.security import hash_password
from app.models.agent import RECORD_FAILED, RECORD_SUCCESS, AgentExecRecord
from app.models.org import Role, User
from app.seed import DEMO_PASSWORD
from httpx import AsyncClient
from sqlalchemy import select
from tests.conftest import csrf_token, login

AUTH = "X-CSRF-Token"


async def _create(
    client: AsyncClient,
    *,
    code: str,
    mode: str = "simple",
    tools: list[str] | None = None,
    chain: list[dict] | None = None,
) -> dict:
    resp = await client.post(
        "/api/v1/agent/configs",
        json={
            "code": code,
            "name": f"用例-{code}",
            "mode": mode,
            "instruction": "根据查到的结果说三句话。",
            "tools": tools if tools is not None else ["query_stock"],
            "chain": chain or [],
            "enable": 1,
        },
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def test_tools_are_server_whitelist(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.get("/api/v1/agent/tools")
    assert resp.status_code == 200, resp.text
    tools = resp.json()["data"]
    names = {item["name"] for item in tools}
    assert names == {
        "query_stock",
        "query_supplier",
        "query_price_history",
        "query_pending_requests",
    }
    # 勾得到的一定是只读档：草稿工具不在这条链路上（建单必须走确认协议）
    assert {item["policy"] for item in tools} == {"read"}


async def test_seeded_configs_cover_both_modes(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    simple = await client.get("/api/v1/agent/configs", params={"mode": "simple"})
    advanced = await client.get("/api/v1/agent/configs", params={"mode": "advanced"})
    assert simple.status_code == 200 and advanced.status_code == 200
    assert [row["code"] for row in simple.json()["data"]["items"]] == ["stock-report"]
    assert [row["code"] for row in advanced.json()["data"]["items"]] == ["replenish-check"]
    assert advanced.json()["data"]["items"][0]["step_count"] == 3


async def test_create_and_update_config(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    created = await _create(client, code="weekly-stock", tools=["query_stock"])
    assert created["mode_label"] == "简易"
    assert created["step_count"] == 1

    resp = await client.post(
        "/api/v1/agent/configs",
        json={
            "id": created["id"],
            "code": "weekly-stock",
            "name": "改过名",
            "mode": "simple",
            "instruction": "改过的指令",
            "tools": ["query_stock", "query_supplier"],
            "chain": [],
            "enable": 1,
        },
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["name"] == "改过名"
    assert len(data["tools"]) == 2


async def test_unknown_tool_is_rejected(client: AsyncClient, seeded: None) -> None:
    """工具名不在白名单里——包括库里手写的名字——一律 400。"""
    await login(client, "admin")
    resp = await client.post(
        "/api/v1/agent/configs",
        json={
            "code": "bad-tool",
            "name": "坏配置",
            "mode": "simple",
            "instruction": "x",
            "tools": ["exec_sql"],
            "chain": [],
            "enable": 1,
        },
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 400
    assert "不允许使用工具" in resp.json()["message"]


async def test_draft_tool_cannot_enter_chain(client: AsyncClient, seeded: None) -> None:
    """草稿工具（draft 档）不在这条链路上：建单必须先人工点确认。"""
    await login(client, "admin")
    resp = await client.post(
        "/api/v1/agent/configs",
        json={
            "code": "draft-in-chain",
            "name": "想直接建单",
            "mode": "advanced",
            "instruction": "x",
            "tools": [],
            "chain": [{"tool": "draft_purchase_request", "args": {}}],
            "enable": 1,
        },
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 400


async def test_advanced_needs_steps_and_simple_needs_tool(
    client: AsyncClient, seeded: None
) -> None:
    await login(client, "admin")
    empty_chain = await client.post(
        "/api/v1/agent/configs",
        json={
            "code": "no-step",
            "name": "空链",
            "mode": "advanced",
            "instruction": "x",
            "tools": [],
            "chain": [],
            "enable": 1,
        },
        headers={AUTH: csrf_token(client)},
    )
    assert empty_chain.status_code == 400
    assert "至少要有一个步骤" in empty_chain.json()["message"]

    no_tool = await client.post(
        "/api/v1/agent/configs",
        json={
            "code": "no-tool",
            "name": "空工具",
            "mode": "simple",
            "instruction": "x",
            "tools": [],
            "chain": [],
            "enable": 1,
        },
        headers={AUTH: csrf_token(client)},
    )
    assert no_tool.status_code == 400
    assert "至少要勾一个工具" in no_tool.json()["message"]


async def test_duplicate_code_is_rejected(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    await _create(client, code="dup-code")
    resp = await client.post(
        "/api/v1/agent/configs",
        json={
            "code": "dup-code",
            "name": "重名",
            "mode": "simple",
            "instruction": "x",
            "tools": ["query_stock"],
            "chain": [],
            "enable": 1,
        },
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 400
    assert "已被占用" in resp.json()["message"]


async def test_run_advanced_chain_records_every_step(client: AsyncClient, seeded: None) -> None:
    """高级形态按顺序跑三步，每步都要有工具、参数、耗时与摘要。"""
    await login(client, "admin")
    page = await client.get("/api/v1/agent/configs", params={"mode": "advanced"})
    config_id = page.json()["data"]["items"][0]["id"]

    resp = await client.post(
        f"/api/v1/agent/configs/{config_id}/run",
        json={"input": "这周该补什么"},
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 200, resp.text
    record = resp.json()["data"]
    assert record["status"] == "success"
    tools = [step["tool"] for step in record["steps"]]
    assert tools == ["query_stock", "query_price_history", "query_supplier"]
    assert [step["seq"] for step in record["steps"]] == [1, 2, 3]
    assert all(step["ok"] for step in record["steps"])
    assert all(step["summary"] for step in record["steps"])
    # 测试环境没有模型端点 → 网关降级为 rule，但事实部分照常产出
    assert record["provider"] == "rule"
    assert record["fallback_reason"] == "no_endpoint"
    assert "低于安全线" in (record["output"] or "")


async def test_run_simple_uses_configured_tools(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    created = await _create(
        client, code="simple-run", tools=["query_stock", "query_pending_requests"]
    )
    resp = await client.post(
        f"/api/v1/agent/configs/{created['id']}/run",
        json={"input": "看看库存"},
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 200, resp.text
    record = resp.json()["data"]
    assert [step["tool"] for step in record["steps"]] == [
        "query_stock",
        "query_pending_requests",
    ]
    assert record["status"] == RECORD_SUCCESS


async def test_disabled_config_cannot_run(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    created = await _create(client, code="stop-me")
    toggle = await client.post(
        f"/api/v1/agent/configs/{created['id']}/enable",
        params={"enable": 0},
        headers={AUTH: csrf_token(client)},
    )
    assert toggle.status_code == 200
    assert toggle.json()["data"]["enable"] == 0

    resp = await client.post(
        f"/api/v1/agent/configs/{created['id']}/run",
        json={"input": "跑一下"},
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 400
    assert "已停用" in resp.json()["message"]


async def test_step_without_permission_marks_record_failed(
    client: AsyncClient, seeded: None
) -> None:
    """自建一个只有 `agent:build` 没有 `inv:stock` 的账号：链跑到第一步就该失败。

    不拿种子账号当反例——种子菜单一改这条用例就假绿（`plan-changes` D-017.4 的教训）。
    """
    async with session_scope() as session:
        role = Role(
            code="builder-only",
            name="只会搭建",
            menu_codes=join_list([Menu.TODO, Menu.AGENT_BUILD]),
            data_scope=1,
        )
        session.add(role)
        await session.flush()
        session.add(
            User(
                username="builder01",
                real_name="只会搭建",
                dept_id=1,
                password_hash=hash_password(DEMO_PASSWORD),
                role_ids=join_list([role.id]),
            )
        )

    await login(client, "builder01")
    created = await client.post(
        "/api/v1/agent/configs",
        json={
            "code": "no-stock-menu",
            "name": "没有库存权限",
            "mode": "simple",
            "instruction": "x",
            "tools": ["query_stock"],
            "chain": [],
            "enable": 1,
        },
        headers={AUTH: csrf_token(client)},
    )
    assert created.status_code == 200, created.text
    config_id = created.json()["data"]["id"]

    resp = await client.post(
        f"/api/v1/agent/configs/{config_id}/run",
        json={"input": "查库存"},
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 200, resp.text
    record = resp.json()["data"]
    assert record["status"] == RECORD_FAILED
    assert record["steps"][0]["ok"] is False
    assert "权限" in (record["steps"][0]["error"] or "")
    assert "执行中断" in (record["output"] or "")

    async with session_scope() as session:
        row = (
            await session.execute(select(AgentExecRecord).where(AgentExecRecord.id == record["id"]))
        ).scalar_one()
        assert row.status == RECORD_FAILED


async def test_records_list_and_menu_separation(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    page = await client.get("/api/v1/agent/configs", params={"mode": "simple"})
    config_id = page.json()["data"]["items"][0]["id"]
    assert (
        await client.post(
            f"/api/v1/agent/configs/{config_id}/run",
            json={"input": "库存怎么样"},
            headers={AUTH: csrf_token(client)},
        )
    ).status_code == 200

    records = await client.get("/api/v1/agent/records")
    assert records.status_code == 200
    assert records.json()["data"]["total"] == 1
    assert records.json()["data"]["items"][0]["config_name"] == "库存周报助手"


async def test_sales_has_neither_build_nor_record(client: AsyncClient, seeded: None) -> None:
    await login(client, "sales01")
    assert (await client.get("/api/v1/agent/configs")).status_code == 403
    assert (await client.get("/api/v1/agent/records")).status_code == 403
    assert (await client.get("/api/v1/agent/tools")).status_code == 403
    # 但任务页（agent:task）他也不该有——三个码各管各的
    assert (await client.get("/api/v1/agent/tasks")).status_code == 403


@pytest.mark.parametrize("text", ["", "   "])
async def test_run_requires_real_input(client: AsyncClient, seeded: None, text: str) -> None:
    await login(client, "admin")
    page = await client.get("/api/v1/agent/configs", params={"mode": "simple"})
    config_id = page.json()["data"]["items"][0]["id"]
    resp = await client.post(
        f"/api/v1/agent/configs/{config_id}/run",
        json={"input": text},
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code in {400, 422}
