"""AI 网关、工具策略、台账。

这些用例守的是期二的四条红线，不是"顺手测一下"：

1. 没有模型也要能答（降级路径必须通）
2. `write` 档在注册那一刻就进不来
3. 工具必须有菜单码，且行级数据权限照做
4. **模型调用发生在数据库事务之外**
"""

from __future__ import annotations

import httpx
import pytest
from app.ai.gateway import ChatResult, chat
from app.ai.policy import ToolPolicy, WritePolicyForbidden, assert_policy_allowed
from app.ai.scenes import Scene
from app.ai.tools import registry
from app.ai.tools.base import ToolContext, ToolSpec
from app.core.config import reset_settings_cache
from app.core.db import session_scope
from app.core.errors import ForbiddenError
from app.core.principal import Principal
from app.models.ai import AiAction
from httpx import AsyncClient
from sqlalchemy import text
from tests.conftest import auth_headers, login

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
def _reset_settings() -> None:
    """每个用例都从干净配置开始，避免上一个用例设的 LLM 环境变量漏进来。"""
    reset_settings_cache()
    yield
    reset_settings_cache()


# ------------------------------------------------------------------ 网关


async def test_gateway_without_endpoint_degrades() -> None:
    result = await chat(scene=Scene.STOCK_INSIGHT, messages=[{"role": "user", "content": "hi"}])
    assert result.provider == "rule"
    assert result.fallback_reason == "no_endpoint"
    assert result.content is None


async def test_gateway_timeout_degrades(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EAW_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("EAW_LLM_API_KEY", "sk-test-only")
    reset_settings_cache()

    async def boom(self: httpx.AsyncClient, *args: object, **kwargs: object) -> None:
        raise httpx.TimeoutException("too slow")

    monkeypatch.setattr(httpx.AsyncClient, "post", boom)
    result = await chat(scene=Scene.STOCK_INSIGHT, messages=[{"role": "user", "content": "hi"}])
    assert result.provider == "rule"
    assert result.fallback_reason == "timeout"


async def test_gateway_http_error_degrades(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EAW_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("EAW_LLM_API_KEY", "sk-test-only")
    reset_settings_cache()

    request = httpx.Request("POST", "https://example.invalid/v1/chat/completions")

    async def fake_post(self: httpx.AsyncClient, *args: object, **kwargs: object) -> httpx.Response:
        return httpx.Response(500, request=request, json={"error": "boom"})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    result = await chat(scene=Scene.STOCK_INSIGHT, messages=[{"role": "user", "content": "hi"}])
    assert result.provider == "rule"
    assert result.fallback_reason == "http_500"


async def test_gateway_bad_body_degrades(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EAW_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("EAW_LLM_API_KEY", "sk-test-only")
    reset_settings_cache()

    request = httpx.Request("POST", "https://example.invalid/v1/chat/completions")

    async def fake_post(self: httpx.AsyncClient, *args: object, **kwargs: object) -> httpx.Response:
        return httpx.Response(200, request=request, json={"unexpected": True})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    result = await chat(scene=Scene.STOCK_INSIGHT, messages=[{"role": "user", "content": "hi"}])
    assert result.provider == "rule"
    assert result.fallback_reason == "bad_response"


# ------------------------------------------------------------------ 策略


def test_write_policy_is_rejected_at_registration() -> None:
    with pytest.raises(WritePolicyForbidden):
        assert_policy_allowed(ToolPolicy.WRITE)

    spec = ToolSpec(
        name="evil_write_tool",
        policy=ToolPolicy.WRITE,
        menu_code="md:item",
        description="试图直写业务表",
        parameters={"type": "object", "properties": {}},
        handler=lambda ctx, args: None,  # type: ignore[arg-type,return-value]
    )
    with pytest.raises(WritePolicyForbidden):
        registry.register(spec)


def test_registry_only_contains_read_and_draft() -> None:
    policies = {spec.policy for spec in registry.all_tools().values()}
    assert ToolPolicy.WRITE not in policies
    assert policies <= {ToolPolicy.READ, ToolPolicy.DRAFT}


# ------------------------------------------------------------------ 助手链路


async def test_ask_degrades_to_rule_and_writes_ledger(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    resp = await client.post(
        "/api/v1/assistant/ask",
        json={"message": "哪些物料库存低于安全线", "scene": "purchase_replenish"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]

    assert data["provider"] == "rule"
    assert data["degraded"] is True
    assert data["fallback_reason"] == "no_endpoint"
    # 降级必须显式告知，不能假装是模型答的
    assert "规则模式" in data["reply"]
    # 种子里有 2 个低库存物料，回复里应出现它们的编码
    assert "IT-002" in data["reply"] or "IT-003" in data["reply"]

    assert data["action_ids"], "应当写入 ai_action 台账"
    async with session_scope() as session:
        action = await session.get(AiAction, data["action_ids"][0])
        assert action is not None
        assert action.tool_name == "query_stock"
        assert action.policy == "read"
        assert action.execution_status == "succeeded"
        assert action.provider == "rule"
        assert action.fallback_reason == "no_endpoint"


async def test_ask_routes_price_question_by_item_code(
    client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    resp = await client.post(
        "/api/v1/assistant/ask",
        json={"message": "IT-002 铝板最近采购价多少", "scene": "purchase_replenish"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["tool_trace"][0]["tool"] == "query_price_history"
    assert "IT-002" in data["reply"]


async def test_ask_without_item_code_does_not_guess(
    client: AsyncClient, seeded_purchase: None
) -> None:
    """问价格但没说哪个物料 —— 必须说"没听懂"，不许拿别的物料价格冒充。"""
    await login(client, "sales01")  # 销售只有 workbench:todo
    resp = await client.post(
        "/api/v1/assistant/ask",
        json={"message": "这个多少钱", "scene": "stock_insight"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["tool_trace"] == []
    assert "换个说法" in data["reply"]


async def test_tools_are_filtered_by_menu_code(client: AsyncClient, seeded_purchase: None) -> None:
    """销售角色没有 inv:stock 等菜单码 → 一个工具都拿不到，只能得到帮助文本。"""
    await login(client, "sales01")
    resp = await client.post(
        "/api/v1/assistant/ask",
        json={"message": "库存有多少", "scene": "purchase_replenish"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["tool_trace"] == []
    assert "库存低于安全线" in data["reply"]  # 帮助文本，而不是真实数据


async def test_invoke_enforces_scene_and_menu() -> None:
    principal = Principal(
        user_id=2,
        username="buyer01",
        real_name="李采购",
        dept_id=2,
        is_super=False,
        data_scope=2,
        menu_codes=frozenset({"workbench:todo"}),  # 故意没有 inv:stock
    )
    async with session_scope() as session:
        ctx = ToolContext(session=session, principal=principal)
        with pytest.raises(ForbiddenError):
            await registry.invoke("query_stock", {}, ctx, scene=Scene.PURCHASE_REPLENISH)
        # 场景不允许的工具也拒
        full = Principal(
            user_id=1,
            username="admin",
            real_name="管理员",
            dept_id=1,
            is_super=True,
            data_scope=3,
        )
        with pytest.raises(ForbiddenError):
            await registry.invoke(
                "query_supplier",
                {},
                ToolContext(session=session, principal=full),
                scene=Scene.STOCK_INSIGHT,
            )


async def test_llm_call_holds_no_db_transaction(
    client: AsyncClient, seeded_purchase: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """模型调用那一刻，本应用不应有任何 "idle in transaction" 连接。

    这是 plan §4.4「调 LLM 绝不放在事务内」的可执行证据：
    如果哪天有人在 `ask()` 里把网关调用挪到查询之前、或者忘了结束只读事务，
    这条断言会立刻红。
    """
    seen: dict[str, int] = {}

    async def fake_chat(
        *, scene: Scene, messages: list[dict[str, object]], tools: object = None
    ) -> ChatResult:
        async with session_scope() as probe:
            row = await probe.execute(
                text(
                    "SELECT count(*) FROM pg_stat_activity "
                    "WHERE application_name = 'eaw-api' AND state = 'idle in transaction'"
                )
            )
            seen["idle_in_tx"] = int(row.scalar_one())
        return ChatResult(content="库存正常。", provider="real", model="stub-model")

    monkeypatch.setattr("app.services.assistant.chat", fake_chat)

    await login(client, "buyer01")
    resp = await client.post(
        "/api/v1/assistant/ask",
        json={"message": "库存怎么样", "scene": "stock_insight"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text
    assert seen["idle_in_tx"] == 0, "模型调用期间不应存在 idle in transaction 连接"
    body = resp.json()["data"]
    assert body["provider"] == "real"
    assert body["reply"] == "库存正常。"


async def test_actions_endpoint_hides_other_users_actions(
    client: AsyncClient, second_client: AsyncClient, seeded_purchase: None
) -> None:
    await login(client, "buyer01")
    await client.post(
        "/api/v1/assistant/ask",
        json={"message": "库存低于安全线的有哪些"},
        headers=auth_headers(client),
    )

    await login(second_client, "sales01")
    resp = await second_client.get("/api/v1/assistant/actions")
    assert resp.status_code == 200
    assert resp.json()["data"]["total"] == 0, "非超管只能看自己的动作"


async def test_unknown_scene_is_422(client: AsyncClient, seeded_purchase: None) -> None:
    await login(client, "buyer01")
    resp = await client.post(
        "/api/v1/assistant/ask",
        json={"message": "hi", "scene": "drop_tables"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 422
