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


async def _reset_org_tables() -> None:
    async with session_scope() as session:
        await session.execute(
            text("TRUNCATE sys_user, sys_role, sys_dept, enterprise RESTART IDENTITY CASCADE")
        )
        await seed_demo_data(session)


@pytest.fixture
async def seeded() -> AsyncIterator[None]:
    """组织数据就绪（演示账号可用）。"""
    await _reset_org_tables()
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
