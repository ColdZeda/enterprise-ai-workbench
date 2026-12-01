"""模型接入密钥（期四补丁 D）：加密存库、write-only、审计不记值、连通性测试的地址闸门。

这一段的红线是"密钥不出圈"：进库是密文，出接口是掩码，进审计是"—"，换密钥后必须
明确告诉人"要重新填"，不能悄悄当成没配（那会静默降级成规则回答）。
"""

from __future__ import annotations

import asyncio
import json

import pytest
from app.core.config import Settings, reset_settings_cache
from app.core.crypto import decrypt, encrypt, mask
from app.core.db import session_scope
from app.kb import providers
from app.models.org import Role, User
from app.models.system import OperLog, SysConfig
from app.services import ai_config
from app.services import settings as config_service
from httpx import AsyncClient
from sqlalchemy import select
from tests.conftest import auth_headers, login

PLAIN_KEY = "sk-abcdef0123456789wxyz"
ENV_KEY = "sk-env9876543210zyxw"


def _group(payload: dict, kind: str) -> dict:
    """从 `/ai-secrets` 的响应里取一组。"""
    return next(item for item in payload["data"]["groups"] if item["kind"] == kind)


async def _row(key: str) -> SysConfig:
    async with session_scope() as session:
        row = (
            await session.execute(select(SysConfig).where(SysConfig.config_key == key))
        ).scalar_one()
        return row


async def _logs(action: str) -> list[OperLog]:
    async with session_scope() as session:
        return list(
            (await session.execute(select(OperLog).where(OperLog.action == action))).scalars().all()
        )


def test_crypto_roundtrip_and_mask() -> None:
    token = encrypt(PLAIN_KEY, secret_key="k" * 40)
    assert token != PLAIN_KEY
    assert decrypt(token, secret_key="k" * 40) == PLAIN_KEY
    # 换密钥 → 解不开（页面要显示"需要重新填写"）
    assert decrypt(token, secret_key="other" * 8) is None
    assert mask(PLAIN_KEY) == "sk-****wxyz"
    assert mask("short") == "****"
    assert mask(None) is None


async def test_key_is_encrypted_in_db(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.put(
        "/api/v1/settings/ai-secrets",
        json={"embed": {"base_url": "https://example.invalid/v1", "api_key": PLAIN_KEY}},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text

    row = await _row(ai_config.config_key("embed", "api_key"))
    assert row.is_secret is True
    assert PLAIN_KEY not in row.config_value  # 库里看不到明文
    assert decrypt(row.config_value, secret_key=Settings().secret_key) == PLAIN_KEY


async def test_response_never_contains_plaintext(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.put(
        "/api/v1/settings/ai-secrets",
        json={"llm": {"base_url": "https://example.invalid/v1", "api_key": PLAIN_KEY}},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text
    assert PLAIN_KEY not in resp.text  # 连响应体里都不能出现

    read = await client.get("/api/v1/settings/ai-secrets")
    assert read.status_code == 200
    assert PLAIN_KEY not in read.text
    group = next(item for item in read.json()["data"]["groups"] if item["kind"] == "llm")
    assert group["api_key_set"] is True
    assert group["api_key_masked"] == "sk-****wxyz"


async def test_blank_key_keeps_previous(client: AsyncClient, seeded: None) -> None:
    """只改模型名时把密钥清掉，是最容易犯的错——留空必须是"不覆盖"。"""
    await login(client, "admin")
    await client.put(
        "/api/v1/settings/ai-secrets",
        json={"rerank": {"base_url": "https://example.invalid/rerank", "api_key": PLAIN_KEY}},
        headers=auth_headers(client),
    )
    resp = await client.put(
        "/api/v1/settings/ai-secrets",
        json={"rerank": {"base_url": "", "api_key": "", "model": "gte-rerank-v2"}},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text
    group = next(item for item in resp.json()["data"]["groups"] if item["kind"] == "rerank")
    assert group["api_key_set"] is True
    assert group["api_key_masked"] == "sk-****wxyz"
    assert group["model"] == "gte-rerank-v2"


async def test_audit_does_not_record_the_key(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    await client.put(
        "/api/v1/settings/ai-secrets",
        json={"embed": {"api_key": PLAIN_KEY}},
        headers=auth_headers(client),
    )
    logs = await _logs("update_ai_secret")
    assert logs, "改密钥必须留痕"
    detail = logs[0].detail or ""
    assert PLAIN_KEY not in detail
    assert "sk-****wxyz" in detail  # 只记尾号，够定位是哪个 key 换了


async def test_requires_superuser_even_with_menu_code(client: AsyncClient, seeded: None) -> None:
    async with session_scope() as session:
        user = (await session.execute(select(User).where(User.username == "buyer01"))).scalar_one()
        role_ids = [int(part) for part in user.role_ids.split(",") if part.strip()]
        roles = (await session.execute(select(Role).where(Role.id.in_(role_ids)))).scalars().all()
        for role in roles:
            codes = [code for code in role.menu_codes.split(",") if code]
            if "system:config" not in codes:
                codes.append("system:config")
            role.menu_codes = ",".join(codes)

    await login(client, "buyer01")
    assert (await client.get("/api/v1/settings/ai-secrets")).status_code == 200
    resp = await client.put(
        "/api/v1/settings/ai-secrets",
        json={"embed": {"api_key": PLAIN_KEY}},
        headers=auth_headers(client),
    )
    assert resp.status_code == 403, resp.text


@pytest.mark.parametrize(
    ("url", "hint"),
    [
        ("file:///etc/passwd", "http"),
        ("http://169.254.169.254/latest/meta-data/", "链路本地"),
        ("http://[::ffff:169.254.169.254]/x", "链路本地"),
    ],
)
async def test_probe_rejects_dangerous_urls(
    client: AsyncClient, seeded: None, url: str, hint: str
) -> None:
    """`file://` 与云元数据段必须在出发前就被拦住（D-029 的第一、三条限制）。"""
    await login(client, "admin")
    resp = await client.post(
        "/api/v1/settings/ai-secrets/probe",
        json={"kind": "llm", "base_url": url, "api_key": "sk-x", "model": "m"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 400, resp.text
    assert hint in resp.json()["message"]


async def test_probe_talks_to_a_real_endpoint(client: AsyncClient, seeded: None) -> None:
    """起一个最小 HTTP 服务当"模型端点"：证明真的发出去了、真的按 200 判通。"""
    requests: list[str] = []

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        head = (await reader.readuntil(b"\r\n\r\n")).decode("utf-8", "replace")
        length = 0
        for line in head.split("\r\n"):
            if line.lower().startswith("content-length:"):
                length = int(line.split(":", 1)[1].strip())
        body = (await reader.readexactly(length)).decode("utf-8", "replace") if length else ""
        requests.append(head + body)
        payload = json.dumps({"ok": True}).encode()
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
            + f"Content-Length: {len(payload)}\r\n\r\n".encode()
            + payload
        )
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(handler, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        await login(client, "admin")
        resp = await client.post(
            "/api/v1/settings/ai-secrets/probe",
            json={
                "kind": "embed",
                "base_url": f"http://127.0.0.1:{port}/v1",
                "api_key": "sk-probe",
                "model": "text-embedding-v3",
            },
            headers=auth_headers(client),
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["ok"] is True, data
        assert data["status_code"] == 200
        assert data["latency_ms"] >= 0
    finally:
        server.close()
        await server.wait_closed()

    assert requests, "请求没发出去？"
    assert "POST /v1/embeddings" in requests[0]
    assert "Authorization: Bearer sk-probe" in requests[0]
    assert "text-embedding-v3" in requests[0]


async def test_probe_unreachable_port_reports_humanly(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.post(
        "/api/v1/settings/ai-secrets/probe",
        json={"kind": "llm", "base_url": "http://127.0.0.1:9", "api_key": "sk-x", "model": "m"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["ok"] is False
    assert "请求失败" in data["message"] or "没有响应" in data["message"]


async def test_swapped_secret_key_marks_undecryptable(client: AsyncClient, seeded: None) -> None:
    """换了 EAW_SECRET_KEY：页面必须说"要重新填"，而不是当成没配。"""
    await login(client, "admin")
    await client.put(
        "/api/v1/settings/ai-secrets",
        json={"embed": {"api_key": PLAIN_KEY}},
        headers=auth_headers(client),
    )
    config_service.clear_cache()
    other = Settings(secret_key="another-secret-key-that-is-long-enough-32")
    async with session_scope() as session:
        group = await ai_config.read_group(session, "embed", conf=other)
    assert group.undecryptable is True
    assert group.api_key is None


async def test_provider_page_values_reach_the_resolver(
    client: AsyncClient, seeded: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """页面填的端点和密钥要能被档位解析看见，否则"填了 key 还是说没配"（B+D 的接缝）。"""
    monkeypatch.setattr(providers, "local_embed_available", lambda: False)
    await login(client, "admin")
    resp = await client.put(
        "/api/v1/settings/ai-secrets",
        json={
            "embed": {
                "base_url": "https://example.invalid/v1",
                "api_key": PLAIN_KEY,
                "model": "text-embedding-v3",
            }
        },
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text

    runtime = await client.put(
        "/api/v1/settings/kb-providers",
        json={"embed_provider": "remote", "rerank_provider": "", "fallback": True},
        headers=auth_headers(client),
    )
    assert runtime.status_code == 200, runtime.text
    embed = runtime.json()["data"]["embed"]
    assert embed["effective"] == "remote"
    assert embed["available"] is True
    assert runtime.json()["data"]["embed_model"] == "text-embedding-v3"


async def test_secret_rows_stay_out_of_the_plain_config_table(
    client: AsyncClient, seeded: None
) -> None:
    """通用参数表不能出现密钥行：密文摆在一个可编辑的输入框里，手改一下就解不开了。"""
    await login(client, "admin")
    await client.put(
        "/api/v1/settings/ai-secrets",
        json={"embed": {"api_key": PLAIN_KEY, "model": "text-embedding-v3"}},
        headers=auth_headers(client),
    )

    listed = await client.get("/api/v1/settings/configs")
    assert listed.status_code == 200
    keys = {row["config_key"] for row in listed.json()["data"]}
    assert "ai.embed_api_key" not in keys
    assert "ai.embed_model" in keys  # 非密钥项照常可见可改
    assert PLAIN_KEY not in listed.text
    assert "gAAAAA" not in listed.text  # 密文也不该出现在这里

    # 直接往密钥键写值要被拒绝（不然就绕过了加密那一层）
    rejected = await client.put(
        "/api/v1/settings/configs",
        json={"items": [{"config_key": "ai.embed_api_key", "config_value": "plain-text"}]},
        headers=auth_headers(client),
    )
    assert rejected.status_code == 400, rejected.text
    assert "模型接入" in rejected.json()["message"]


async def test_bad_url_rejected_on_save(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.put(
        "/api/v1/settings/ai-secrets",
        json={"embed": {"base_url": "ftp://example.com/v1"}},
        headers=auth_headers(client),
    )
    assert resp.status_code == 400, resp.text
    assert "http" in resp.json()["message"]


async def test_probe_without_configuration_asks_for_it(client: AsyncClient, seeded: None) -> None:
    """什么都没填就点测试：要说"先填端点"，而不是拿空 URL 去发请求。"""
    await login(client, "admin")
    resp = await client.post(
        "/api/v1/settings/ai-secrets/probe",
        json={"kind": "rerank"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 400, resp.text
    assert "端点" in resp.json()["message"]


# ---------------- 回显口径（D-039）：页面值 + `.env` 兜底 ----------------


async def test_env_only_configuration_reads_ready(
    client: AsyncClient, seeded: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`.env` 配好、页面从没存过：这一行必须说"已就绪（来源 .env）"。

    之前的病：接口只读库里的页面值，于是三行全显示"未就绪"，而同屏档位卡写着"云端生效"、
    向量统计挂着 `remote:qwen3.7-...`——管理员照着这张表重填一遍，页面值从此压住 `.env`。
    """
    monkeypatch.setenv("EAW_EMBED_BASE_URL", "https://env.invalid/v1")
    monkeypatch.setenv("EAW_EMBED_API_KEY", ENV_KEY)
    monkeypatch.setenv("EAW_EMBED_REMOTE_MODEL", "env-embed-model")
    reset_settings_cache()

    await login(client, "admin")
    resp = await client.get("/api/v1/settings/ai-secrets")
    assert resp.status_code == 200, resp.text
    group = _group(resp.json(), "embed")
    # 页面确实什么都没存
    assert group["base_url"] is None
    assert group["model"] is None
    # `.env` 那份要看得见
    assert group["env_base_url"] == "https://env.invalid/v1"
    assert group["env_model"] == "env-embed-model"
    assert group["env_key_set"] is True
    assert group["source"] == "env"
    assert group["key_from"] == "env"
    assert group["ready"] is True
    # 密钥只给布尔：`.env` 的明文同样不许出现在响应里
    assert ENV_KEY not in resp.text


async def test_page_values_win_over_env_in_the_view(
    client: AsyncClient, seeded: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """页面端点 + `.env` 模型/密钥 = 混合来源，仍然算就绪，且页面值优先。"""
    monkeypatch.setenv("EAW_EMBED_BASE_URL", "https://env.invalid/v1")
    monkeypatch.setenv("EAW_EMBED_API_KEY", ENV_KEY)
    monkeypatch.setenv("EAW_EMBED_REMOTE_MODEL", "env-embed-model")
    reset_settings_cache()

    await login(client, "admin")
    await client.put(
        "/api/v1/settings/ai-secrets",
        json={"embed": {"base_url": "https://page.invalid/v1"}},
        headers=auth_headers(client),
    )
    group = _group((await client.get("/api/v1/settings/ai-secrets")).json(), "embed")
    assert group["base_url"] == "https://page.invalid/v1"
    assert group["env_base_url"] == "https://env.invalid/v1"  # `.env` 那份仍在，只是被盖住
    assert group["source"] == "page+env"
    assert group["ready"] is True


async def test_rerank_key_inherited_from_page_embed_is_visible(
    client: AsyncClient, seeded: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """精排 key 留空、页面的向量那组填了 key：表格要说清"沿用页面向量组"，并算就绪。

    D-036 只修了探针，表格仍读不继承的那份，于是精排明明能用却显示"未就绪"。
    """
    monkeypatch.setenv("EAW_RERANK_BASE_URL", "https://env.invalid/rerank")
    monkeypatch.setenv("EAW_RERANK_REMOTE_MODEL", "env-rerank-model")
    reset_settings_cache()

    await login(client, "admin")
    await client.put(
        "/api/v1/settings/ai-secrets",
        json={"embed": {"api_key": PLAIN_KEY}},
        headers=auth_headers(client),
    )
    resp = await client.get("/api/v1/settings/ai-secrets")
    group = _group(resp.json(), "rerank")
    assert group["api_key_set"] is False  # 页面这组自己没填
    assert group["key_from"] == "embed_page"
    assert group["ready"] is True
    assert PLAIN_KEY not in resp.text


async def test_probe_falls_back_to_env_values(
    client: AsyncClient, seeded: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """页面空着、`.env` 有端点：测试要真的发出去，而不是 400「还没填端点」。"""
    monkeypatch.setenv("EAW_LLM_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("EAW_LLM_API_KEY", "sk-probe-env")
    reset_settings_cache()

    await login(client, "admin")
    resp = await client.post(
        "/api/v1/settings/ai-secrets/probe",
        json={"kind": "llm"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["ok"] is False  # 端口没人听，但请求确实发出去了
    assert "请求失败" in data["message"] or "没有响应" in data["message"]


async def test_unconfigured_group_is_honest(client: AsyncClient, seeded: None) -> None:
    """两处都没有：就绪为假、来源写"未配置"，不冒充。"""
    await login(client, "admin")
    group = _group((await client.get("/api/v1/settings/ai-secrets")).json(), "llm")
    assert group["ready"] is False
    assert group["source"] == "none"
    assert group["key_from"] == "none"
    assert group["env_base_url"] is None
