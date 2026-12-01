"""检索档位（期四补丁 B）：页面覆盖 `.env`、能力检测、降级、缓存与权限。

这一层的价值全在"**算得对且说得清**"：

1. 页面设置要真的覆盖 `.env`，留空要真的落回 `.env`；
2. 选了本机跑不了的档，要么退云端（日志/页面上写明原因），要么退 `off`——**不能假装成功**；
3. 改完必须清缓存，否则"页面切了、要重启才生效"（`AGENTS.md` §5 #24）；
4. 改档决定全公司问答走哪条路，所以除了菜单码**还要超管**。
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from app.core.config import Settings, get_settings
from app.core.db import session_scope
from app.kb import embedding as embedding_module
from app.kb import providers
from app.kb import rerank as rerank_module
from app.models.kb import EMBEDDING_DIM, VECTOR_DONE, KbChunk, KbDocument
from app.models.org import Role, User
from app.services import settings as config_service
from httpx import AsyncClient
from sqlalchemy import select
from tests.conftest import auth_headers, login

AUTH = "X-CSRF-Token"


@pytest.fixture(autouse=True)
def _clean_caches() -> Iterator[None]:
    """provider 实例与"能力检测"都是进程级缓存，用例之间必须隔离。"""
    providers.clear_capability_cache()
    embedding_module.clear_embedder_cache()
    rerank_module.clear_reranker_cache()
    yield
    providers.clear_capability_cache()
    embedding_module.clear_embedder_cache()
    rerank_module.clear_reranker_cache()


def _conf(**overrides: object) -> Settings:
    """一份确定的配置，不依赖本机 `.env`。"""
    base: dict[str, object] = {
        "embed_provider": "local",
        "embed_model": "probe-embed",
        "embed_dim": 1024,
        "embed_base_url": None,
        "embed_api_key": None,
        "rerank_provider": "local",
        "rerank_model": "probe-rerank",
        "rerank_base_url": None,
        "rerank_api_key": None,
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


async def _set(key: str, value: str, *, value_type: str = "str") -> None:
    async with session_scope() as session:
        await config_service.upsert_config(
            session,
            key=key,
            value=value,
            value_type=value_type,
            name=key,
            group_code="kb",
            remark="用例写入",
            updated_by=0,
        )
    config_service.clear_cache()


async def test_page_value_overrides_env() -> None:
    await _set(providers.CONFIG_EMBED_PROVIDER, "remote")

    async with session_scope() as session:
        eff = await providers.resolve(session, _conf(embed_provider="off"))

    assert eff.embed.choice == "remote"
    assert eff.embed.page_value == "remote"
    # 生效值是降级来的，所以来源是 fallback 而不是 page；页面靠 page_value 回显用户选了什么
    assert eff.embed.source == providers.SOURCE_FALLBACK
    # 页面选了 remote 但没配端点 → 判定不可用，并给出原因，而不是"假装能用"
    assert eff.embed.available is False
    assert eff.embed.effective == "off"
    assert "EAW_EMBED_BASE_URL" in (eff.embed.ready_reason or "")
    assert eff.settings.embed_provider == "off"


async def test_blank_page_value_falls_back_to_env() -> None:
    await _set(providers.CONFIG_EMBED_PROVIDER, "")

    async with session_scope() as session:
        eff = await providers.resolve(session, _conf(embed_provider="off"))

    assert eff.embed.page_value is None
    assert eff.embed.choice == "off"
    assert eff.embed.source == providers.SOURCE_ENV
    assert eff.embed.effective == "off"


async def test_local_unavailable_falls_back_to_remote(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(providers, "local_embed_available", lambda: False)
    await _set(providers.CONFIG_EMBED_PROVIDER, "local")
    await _set(providers.CONFIG_FALLBACK, "true", value_type="bool")

    async with session_scope() as session:
        eff = await providers.resolve(
            session,
            _conf(embed_base_url="https://example.invalid/v1", embed_api_key="sk-probe"),
        )

    assert eff.fallback is True
    assert eff.embed.choice == "local"
    assert eff.embed.available is False
    assert eff.embed.effective == "remote"
    assert eff.embed.source == providers.SOURCE_FALLBACK
    assert "自动回退" in (eff.embed.ready_reason or "")
    # 生效值必须同步进 Settings：下游 `get_embedder(conf)` 只看这个字段
    assert eff.settings.embed_provider == "remote"


async def test_fallback_off_goes_straight_to_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(providers, "local_embed_available", lambda: False)
    await _set(providers.CONFIG_EMBED_PROVIDER, "local")
    await _set(providers.CONFIG_FALLBACK, "false", value_type="bool")

    async with session_scope() as session:
        eff = await providers.resolve(
            session,
            _conf(embed_base_url="https://example.invalid/v1", embed_api_key="sk-probe"),
        )

    assert eff.fallback is False
    assert eff.embed.effective == "off"
    assert "已退到 off" in (eff.embed.ready_reason or "")


async def test_fallback_on_but_remote_not_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    """回退开着但云端也没配：原因里必须两个都有，否则看不出为什么是 off。"""
    monkeypatch.setattr(providers, "local_embed_available", lambda: False)
    await _set(providers.CONFIG_EMBED_PROVIDER, "local")
    await _set(providers.CONFIG_FALLBACK, "true", value_type="bool")

    async with session_scope() as session:
        eff = await providers.resolve(session, _conf())

    assert eff.embed.effective == "off"
    assert "没装本地向量依赖" in (eff.embed.ready_reason or "")
    assert "自动回退也失败" in (eff.embed.ready_reason or "")


async def test_rerank_resolved_independently(monkeypatch: pytest.MonkeyPatch) -> None:
    """两档各算各的：精排不可用不该把向量也拖下水。"""
    monkeypatch.setattr(providers, "local_embed_available", lambda: True)
    monkeypatch.setattr(providers, "local_rerank_available", lambda: False)
    await _set(providers.CONFIG_RERANK_PROVIDER, "local")

    async with session_scope() as session:
        eff = await providers.resolve(session, _conf(embed_provider="local"))

    assert eff.embed.effective == "local"
    assert eff.rerank.effective == "off"
    assert eff.settings.rerank_provider == "off"
    assert eff.settings.embed_provider == "local"


async def test_put_requires_superuser_even_with_menu_code(
    client: AsyncClient, seeded: None
) -> None:
    """有 `system:config` 也不行：改档等于改全公司问答行为，只给超管。"""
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
    # 菜单码是有的：能看参数配置
    assert (await client.get("/api/v1/settings/configs")).status_code == 200

    resp = await client.put(
        "/api/v1/settings/kb-providers",
        json={"embed_provider": "off", "rerank_provider": "off", "fallback": True},
        headers=auth_headers(client),
    )
    assert resp.status_code == 403, resp.text
    assert "超级管理员" in resp.json()["message"]


async def test_put_applies_clears_cache_and_reports(
    client: AsyncClient, seeded: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(providers, "local_embed_available", lambda: True)
    monkeypatch.setattr(providers, "local_rerank_available", lambda: False)
    await login(client, "admin")

    # 先把 provider 缓存填上：不填就看不出"有没有清"
    embedding_module.get_embedder(get_settings())
    rerank_module.get_reranker(get_settings())
    assert embedding_module._build_embedder.cache_info().currsize >= 1
    assert rerank_module._build_reranker.cache_info().currsize >= 1

    resp = await client.put(
        "/api/v1/settings/kb-providers",
        json={"embed_provider": "local", "rerank_provider": "local", "fallback": False},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]

    assert data["embed"]["page_value"] == "local"
    assert data["embed"]["effective"] == "local"
    assert data["embed"]["source"] == "page"
    assert data["rerank"]["effective"] == "off"  # 精排本机没依赖，且回退已关
    assert data["fallback"] is False

    # 三处缓存都要清：sys_config 的 60 秒缓存、两个 provider 的 lru_cache
    assert embedding_module._build_embedder.cache_info().currsize == 0
    assert rerank_module._build_reranker.cache_info().currsize == 0

    async with session_scope() as session:
        assert await config_service.get_raw(session, providers.CONFIG_FALLBACK) == "false"

    # 审计只写档位变化，不写别的
    runtime = await client.get("/api/v1/settings/runtime")
    assert runtime.json()["data"]["embed"]["page_value"] == "local"


async def test_runtime_counts_stale_vectors(
    client: AsyncClient, seeded: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """换档之后：同指纹的算"已向量化"，不同指纹的算"过期"（不参与检索）。"""
    # 指纹里的模型名来自真实配置（接口用的是 get_settings()），不能写死
    current = f"local:{get_settings().embed_model}"
    async with session_scope() as session:
        for title, fingerprint in (("同档文档", current), ("旧档文档", "remote:旧模型")):
            doc = KbDocument(
                title=title,
                source_name=f"{title}.md",
                content_hash=title,
                vector_status=VECTOR_DONE,
                chunk_count=1,
            )
            session.add(doc)
            await session.flush()
            session.add(
                KbChunk(
                    doc_id=doc.id,
                    ordinal=0,
                    text="制度原文",
                    section_path=title,
                    embedding=[0.0] * EMBEDDING_DIM,
                    embedding_model=fingerprint,
                )
            )
        await session.commit()

    monkeypatch.setattr(providers, "local_embed_available", lambda: True)
    await login(client, "admin")
    resp = await client.put(
        "/api/v1/settings/kb-providers",
        json={"embed_provider": "local", "rerank_provider": "", "fallback": True},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text
    vector = resp.json()["data"]["vector"]
    assert vector["total"] == 2
    assert vector["done"] == 1
    assert vector["stale"] == 1


async def test_rerank_key_falls_back_to_embed_key() -> None:
    """精排 key 留空 = 沿用向量那组的（D-036）。

    百炼一串 key 同时管向量与精排；让人粘两遍既蠢又容易粘错。
    **只继承 key**：端点（`/compatible-mode/v1` vs 完整 rerank 端点）与模型名都不一样。
    """
    conf = _conf(
        embed_provider="remote",
        embed_base_url="https://dashscope.test/compatible-mode/v1",
        embed_api_key="sk-embed",
        rerank_provider="remote",
        rerank_base_url="https://dashscope.test/services/rerank/text-rerank/text-rerank",
        rerank_api_key=None,
    )
    async with session_scope() as session:
        eff = await providers.resolve(session, conf)

    assert eff.settings.rerank_api_key == "sk-embed"
    # 端点与模型名不跟着借
    assert eff.settings.rerank_base_url == conf.rerank_base_url
    assert eff.settings.rerank_model == "probe-rerank"
    # 借到之后精排算"就绪"，否则页面会说"端点或密钥没配全"
    assert eff.rerank.effective == "remote"
    assert eff.rerank.available is True
    assert eff.rerank.ready_reason is None


async def test_explicit_rerank_key_wins_over_embed_key() -> None:
    """两处都填了就以精排自己的为准——继承只是兜底，不是覆盖。"""
    conf = _conf(
        embed_api_key="sk-embed",
        rerank_provider="remote",
        rerank_base_url="https://dashscope.test/services/rerank/text-rerank/text-rerank",
        rerank_api_key="sk-rerank",
    )
    async with session_scope() as session:
        eff = await providers.resolve(session, conf)

    assert eff.settings.rerank_api_key == "sk-rerank"
    assert eff.rerank.available is True


async def test_both_keys_missing_still_reports_not_ready() -> None:
    """两组都没 key 时**不能**借出一个空字符串来冒充就绪。"""
    conf = _conf(
        embed_api_key=None,
        rerank_provider="remote",
        rerank_base_url="https://dashscope.test/services/rerank/text-rerank/text-rerank",
        rerank_api_key=None,
    )
    async with session_scope() as session:
        eff = await providers.resolve(session, conf)

    assert eff.settings.rerank_api_key is None
    assert eff.rerank.available is False
    assert eff.rerank.ready_reason is not None


async def test_slot_model_follows_the_effective_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """页面显示的模型名必须是**这一档真正的模型**（D-037）。

    之前 local / remote 共用一个 `EAW_EMBED_MODEL`，切到 local 时页面显示的是
    `qwen3.7-text-embedding-flash`，而实际加载的是本地 bge-m3——用户一眼就能看出不对。
    """
    monkeypatch.setattr(providers, "local_embed_available", lambda: True)
    # 同文件里别的用例往 sys_config 写过页面档位，这里先清掉才看得到 `.env` 那一档
    await _set(providers.CONFIG_EMBED_PROVIDER, "")
    await _set(providers.CONFIG_RERANK_PROVIDER, "")
    conf = _conf(
        embed_model="local-embed",
        embed_remote_model="cloud-embed",
        embed_provider="local",
        rerank_model="local-rerank",
        rerank_remote_model="cloud-rerank",
        rerank_provider="remote",
        rerank_base_url="https://dashscope.test/services/rerank/text-rerank/text-rerank",
        rerank_api_key="sk-x",
    )
    async with session_scope() as session:
        eff = await providers.resolve(session, conf)

    assert eff.embed.effective == "local"
    assert eff.embed.model == "local-embed"
    assert eff.rerank.effective == "remote"
    assert eff.rerank.model == "cloud-rerank"


async def test_remote_model_falls_back_to_the_local_name() -> None:
    """没配 `_REMOTE_MODEL` 的老配置不能因此变成空模型名（向后兼容）。"""
    await _set(providers.CONFIG_EMBED_PROVIDER, "")
    await _set(providers.CONFIG_RERANK_PROVIDER, "")
    conf = _conf(
        embed_model="only-one-name",
        embed_remote_model=None,
        embed_provider="remote",
        embed_base_url="https://dashscope.test/compatible-mode/v1",
        embed_api_key="sk-x",
    )
    async with session_scope() as session:
        eff = await providers.resolve(session, conf)

    assert eff.embed.effective == "remote"
    assert eff.embed.model == "only-one-name"
