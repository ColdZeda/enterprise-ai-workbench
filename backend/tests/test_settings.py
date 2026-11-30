"""系统配置与操作日志的用例。

三条主线：
1. 配置**真的生效**（改审批门槛 → 门槛变），不是改完只看页面好看；
2. 操作日志**由中间件自动写**（不靠业务代码记得调），且只记写操作；
3. 权限分开（`system:config` 与 `system:log` 互不代劳）。
"""

from __future__ import annotations

from decimal import Decimal

from app.core import audit
from app.core.db import session_scope
from app.models.system import OperLog, SysConfig
from app.services import settings as config_service
from app.services.purchase import approval_threshold
from httpx import AsyncClient
from sqlalchemy import select
from starlette.requests import Request
from tests.conftest import csrf_token, login

AUTH = "X-CSRF-Token"


async def _oper_logs(path: str | None = None) -> list[OperLog]:
    async with session_scope() as session:
        statement = select(OperLog).order_by(OperLog.id)
        if path:
            statement = statement.where(OperLog.path == path)
        return list((await session.execute(statement)).scalars().all())


async def test_configs_are_seeded(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.get("/api/v1/settings/configs")
    assert resp.status_code == 200, resp.text
    rows = resp.json()["data"]
    keys = {row["config_key"] for row in rows}
    assert "purchase.approval_threshold" in keys
    # 预留键必须带"预留"字样，否则下一个人会以为改了有用
    reserved = [row for row in rows if row["config_key"] == "kb.reject_threshold"]
    assert reserved and "预留" in (reserved[0]["remark"] or "")
    assert all(row["group_label"] for row in rows)


async def test_threshold_config_actually_drives_purchase(client: AsyncClient, seeded: None) -> None:
    """改掉门槛 → `approval_threshold()` 跟着变。配置不接进业务就是摆设。"""
    async with session_scope() as session:
        assert await approval_threshold(session) == Decimal("5000")

    await login(client, "admin")
    resp = await client.put(
        "/api/v1/settings/configs",
        json={"items": [{"config_key": "purchase.approval_threshold", "config_value": "100"}]},
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["changed"] == 1

    async with session_scope() as session:
        assert await approval_threshold(session) == Decimal("100")


async def test_update_writes_detail_into_oper_log(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.put(
        "/api/v1/settings/configs",
        json={"items": [{"config_key": "demo.banner", "config_value": "演示环境，数据可随意改"}]},
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 200, resp.text

    logs = await _oper_logs("/api/v1/settings/configs")
    assert len(logs) == 1, [row.path for row in logs]
    row = logs[0]
    assert row.module == "settings"
    assert row.action == "update_config"
    assert row.status_code == 200
    assert row.username == "admin"
    # 人话：改了哪个键、从什么改成什么
    assert "工作台横幅文案" in (row.detail or "")
    assert "→" in (row.detail or "")


async def test_oper_log_only_records_write_requests(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    before = len(await _oper_logs())

    # GET 不记：访问日志里已经有，再记一份只是让表变大
    for _ in range(3):
        assert (await client.get("/api/v1/settings/configs")).status_code == 200
    assert len(await _oper_logs()) == before

    # 业务写请求自动记，不需要业务代码记得调
    resp = await client.post(
        "/api/v1/org/depts",
        json={"name": "测试部", "code": "TST"},
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code in {200, 201}, resp.text
    logs = await _oper_logs("/api/v1/org/depts")
    assert len(logs) == 1
    assert logs[0].method == "POST"
    assert logs[0].module == "org"
    assert logs[0].user_id > 0


async def test_failed_write_is_logged_too(client: AsyncClient, seeded: None) -> None:
    """写失败也要留痕：403 的尝试和 200 的成功一样重要。"""
    await login(client, "sales01")
    resp = await client.post(
        "/api/v1/org/depts",
        json={"name": "越权部", "code": "NOPE"},
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 403
    logs = await _oper_logs("/api/v1/org/depts")
    assert len(logs) == 1
    assert logs[0].status_code == 403
    assert logs[0].username == "sales01"


async def test_bad_value_is_rejected_and_nothing_changes(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.put(
        "/api/v1/settings/configs",
        json={"items": [{"config_key": "system.list_page_size", "config_value": "二十"}]},
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 400, resp.text
    assert "整数" in resp.json()["message"]

    async with session_scope() as session:
        row = (
            await session.execute(
                select(SysConfig).where(SysConfig.config_key == "system.list_page_size")
            )
        ).scalar_one()
        assert row.config_value == "20"


async def test_bool_value_is_normalised(client: AsyncClient, seeded: None) -> None:
    """`"False"` 必须落成 `"false"`：大小写混着存，前端读出来就是两个值。"""
    async with session_scope() as session:
        session.add(
            SysConfig(
                config_key="demo.flag",
                name="演示开关",
                config_value="false",
                value_type="bool",
                group_code="system",
                remark="用例专用",
            )
        )
    await login(client, "admin")
    resp = await client.put(
        "/api/v1/settings/configs",
        json={"items": [{"config_key": "demo.flag", "config_value": " TRUE "}]},
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 200, resp.text
    async with session_scope() as session:
        row = (
            await session.execute(select(SysConfig).where(SysConfig.config_key == "demo.flag"))
        ).scalar_one()
        assert row.config_value == "true"


async def test_menu_codes_are_separate(client: AsyncClient, seeded: None) -> None:
    """`sales01` 没有 `system:config` 也没有 `system:log`：两个接口都该 403。"""
    await login(client, "sales01")
    assert (await client.get("/api/v1/settings/configs")).status_code == 403
    assert (await client.get("/api/v1/settings/oper-logs")).status_code == 403
    # 横幅不要菜单码：工作台人人能进，文案不能因为没权限就空着
    banner = await client.get("/api/v1/settings/banner")
    assert banner.status_code == 200
    assert "text" in banner.json()["data"]


async def test_banner_follows_config(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.put(
        "/api/v1/settings/configs",
        json={"items": [{"config_key": "demo.banner", "config_value": "今天演示采购链"}]},
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 200
    banner = await client.get("/api/v1/settings/banner")
    assert banner.json()["data"] == {"text": "今天演示采购链", "enabled": True}


async def test_runtime_is_read_only_echo(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.get("/api/v1/settings/runtime")
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert {"app_env", "embed_provider", "rerank_provider", "llm_model"} <= set(data)
    # 只读：没有 PUT 入口（写就返回 405）
    assert (
        await client.put("/api/v1/settings/runtime", json={}, headers={AUTH: csrf_token(client)})
    ).status_code == 405


async def test_detail_is_redacted_and_truncated() -> None:
    """detail 里粘了口令 / 密钥，落库前必须打码——它是给人翻的，不是给人抄的。"""
    request = Request({"type": "http", "method": "POST", "path": "/x", "headers": [], "state": {}})
    audit.set_detail(
        request,
        "password=Eaw@2026demo token=abcdef123456 " + "长" * 3000,
        module="settings",
        action="update_config",
    )
    info = audit.read(request)
    assert info.detail is not None
    assert "Eaw@2026demo" not in info.detail
    assert "abcdef123456" not in info.detail
    assert len(info.detail) <= audit.MAX_DETAIL


async def test_config_cache_is_cleared_on_update(client: AsyncClient, seeded: None) -> None:
    """缓存不能把改完的值盖住：写配置时清缓存，读到的必须是新值。"""
    await login(client, "admin")
    async with session_scope() as session:
        assert await config_service.get_raw(session, "demo.banner") == ""
    resp = await client.put(
        "/api/v1/settings/configs",
        json={"items": [{"config_key": "demo.banner", "config_value": "缓存测试"}]},
        headers={AUTH: csrf_token(client)},
    )
    assert resp.status_code == 200
    async with session_scope() as session:
        assert await config_service.get_raw(session, "demo.banner") == "缓存测试"
