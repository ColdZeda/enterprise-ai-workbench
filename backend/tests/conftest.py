"""pytest 公共夹具。

约定：需要真实 PostgreSQL 的测试打 `@pytest.mark.db`，CI 里一定会跑；
本地没起库时可以 `pytest -m "not db"` 先过一遍纯逻辑测试。
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from app.core.db import dispose_engine
from app.main import create_app
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient


@pytest.fixture(scope="session")
def app() -> FastAPI:
    return create_app()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest.fixture(scope="session", autouse=True)
async def _cleanup_engine() -> AsyncIterator[None]:
    """测试结束释放连接池，否则 Windows 上事件循环关闭会报未回收连接。"""
    yield
    await dispose_engine()
