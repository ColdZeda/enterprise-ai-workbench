"""pytest 公共夹具。

约定：需要真实 PostgreSQL 的测试打 `@pytest.mark.db`，CI 里一定会跑；
本地没起库时可以 `pytest -m "not db"` 先过一遍纯逻辑测试。

每个用例前把四张组织表清空并重写种子数据——数据量很小（4 部门 / 4 角色 / 4 账号），
比事务回滚更直观：出问题时直接连库看，看到的就是这个用例留下的状态。
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator

import pytest
from app.core.config import reset_settings_cache
from app.core.db import dispose_engine, session_scope
from app.main import create_app
from app.seed import DEMO_PASSWORD, seed_demo_data
from app.services.auth import reset_throttle
from app.services.settings import clear_cache as clear_config_cache
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

# AI 三组：测试里一律压回 Settings 的默认值（= CI 上没有 `.env` 时的样子），见下面的 autouse 夹具
_AI_ENV_DEFAULTS = {
    "EAW_LLM_BASE_URL": "",
    "EAW_LLM_API_KEY": "",
    "EAW_LLM_MODEL": "gpt-4o-mini",
    "EAW_EMBED_PROVIDER": "off",
    "EAW_EMBED_MODEL": "bge-m3",
    "EAW_EMBED_DIM": "1024",
    "EAW_EMBED_BATCH_SIZE": "10",
    "EAW_EMBED_SEND_DIMENSIONS": "false",
    "EAW_EMBED_BASE_URL": "",
    "EAW_EMBED_API_KEY": "",
    "EAW_EMBED_REMOTE_MODEL": "",
    "EAW_RERANK_PROVIDER": "off",
    "EAW_RERANK_MODEL": "bge-reranker-v2-m3",
    "EAW_RERANK_TOP_N": "10",
    "EAW_RERANK_BASE_URL": "",
    "EAW_RERANK_API_KEY": "",
    "EAW_RERANK_REMOTE_MODEL": "",
}


@pytest.fixture(autouse=True)
def _no_real_model_endpoints(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """测试**绝不打真模型**，也**不读开发者 `.env` 里的模型设置**。

    2026-12-02 连踩两次：
    ① dev 的 `backend/.env` 一填上真 key，`test_gateway_without_endpoint_degrades` 这类用例
       就真的去请求了 DeepSeek——它断言"没有端点所以降级"，实际拿回了回答；
    ② 把 `.env` 的档位改成 `remote` 之后，`test_provider_off_marks_document_disabled` 又红了：
       它要求"没配 provider 时的原因文本"，而 `.env` 让生效档变成 remote 又不可用，原因文本换了。

    两次都是同一个病根：**用例在悄悄依赖开发者本机 `.env`**，而 CI 没有这个文件。
    所以这里把三组显式压回 `Settings` 的默认值（优先级高于 `.env`），本地与 CI 才是同一套行为。
    需要端点的用例照旧在用例体里 `monkeypatch.setenv`——后设的赢。
    """
    for key, value in _AI_ENV_DEFAULTS.items():
        monkeypatch.setenv(key, value)
    reset_settings_cache()
    yield
    reset_settings_cache()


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
