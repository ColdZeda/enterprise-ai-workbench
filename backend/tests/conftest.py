"""pytest 公共夹具。

约定：需要真实 PostgreSQL 的测试打 `@pytest.mark.db`，CI 里一定会跑；
本地没起库时可以 `pytest -m "not db"` 先过一遍纯逻辑测试。

每个用例前把四张组织表清空并重写种子数据——数据量很小（4 部门 / 4 角色 / 4 账号），
比事务回滚更直观：出问题时直接连库看，看到的就是这个用例留下的状态。
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from app.core.db import dispose_engine, session_scope
from app.main import create_app
from app.seed import DEMO_PASSWORD, seed_demo_data
from app.services.auth import reset_throttle
from app.services.settings import clear_cache as clear_config_cache
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text


@pytest.fixture(scope="session")
def app() -> FastAPI:
    return create_app()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest.fixture
async def second_client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """第二个独立会话，用来测"低权限用户 vs 管理员"这类双身份场景。"""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest.fixture(scope="session", autouse=True)
async def _cleanup_engine() -> AsyncIterator[None]:
    """测试结束释放连接池，否则 Windows 上事件循环关闭会报未回收连接。"""
    yield
    await dispose_engine()


# 显式列出所有业务表：业务表的 enterprise_id 是普通列（plan §3.5 不建组合外键），
# 所以 TRUNCATE 的 CASCADE 到不了它们，必须自己点全。
_ALL_TABLES = (
    "sys_config",
    "agent_exec_record",
    "agent_config",
    "kb_chat_history",
    "inv_stock_warn",
    # 操作日志没有外键、也不会被业务引用，但它由中间件在**每个写请求**后插入一条；
    # 不清它，上一个用例的日志会漂到下一个用例的分页断言里
    "sys_oper_log",
    "sys_notice",
    "agent_exec_log",
    "agent_task",
    "biz_risk",
    "partner_settle_flow",
    "partner_performance",
    "partner_settle_rule",
    "partner_config",
    "prod_work_order",
    "so_order_item",
    "so_order",
    "crm_follow",
    "crm_daily_report",
    "crm_customer",
    "kb_chunk",
    "kb_document",
    "inv_movement",
    "fin_payment",
    "fin_payable",
    "pr_receipt_item",
    "pr_receipt",
    "pr_approval",
    "pr_request_item",
    "pr_request",
    "ai_draft",
    "ai_action",
    "md_item",
    "md_supplier",
    "sys_user",
    "sys_role",
    "sys_dept",
    "enterprise",
)


async def _reset_all_tables(*, with_history: bool) -> None:
    async with session_scope() as session:
        await session.execute(text(f"TRUNCATE {', '.join(_ALL_TABLES)} RESTART IDENTITY CASCADE"))
        # 单据号序列不在 TRUNCATE 范围内，单独重置，让断言里的单号可预测
        for sequence in (
            "seq_pr_request_no",
            "seq_pr_receipt_no",
            "seq_fin_payment_no",
            "seq_so_order_no",
            "seq_prod_work_order_no",
        ):
            await session.execute(text(f"ALTER SEQUENCE {sequence} RESTART WITH 1"))
        await seed_demo_data(session, with_history=with_history)
    # 配置有 60 秒进程内缓存，跨用例必须清：否则上一个用例改的门槛会漂到下一个用例
    clear_config_cache()


@pytest.fixture
async def seeded() -> AsyncIterator[None]:
    """组织 + 主数据就绪（不带历史单据），供认证/权限用例使用。"""
    await _reset_all_tables(with_history=False)
    reset_throttle()
    yield
    reset_throttle()


@pytest.fixture
async def seeded_purchase() -> AsyncIterator[None]:
    """组织 + 主数据 + 2 张历史采购单（5 条流水 / 2 张应付，其中 1 张逾期）。"""
    await _reset_all_tables(with_history=True)
    reset_throttle()
    yield
    reset_throttle()


def csrf_token(client: AsyncClient) -> str:
    """从 cookie jar 取双重提交用的令牌。"""
    token = client.cookies.get("eaw_csrf")
    assert token, "登录后应当有 CSRF cookie"
    return token


async def login(
    client: AsyncClient, username: str, password: str = DEMO_PASSWORD
) -> dict[str, object]:
    resp = await client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )
    assert resp.status_code == 200, resp.text
    payload: dict[str, object] = resp.json()["data"]
    return payload


def auth_headers(client: AsyncClient) -> dict[str, str]:
    return {"X-CSRF-Token": csrf_token(client)}
