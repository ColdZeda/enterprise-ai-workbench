"""切档之后旧向量的处置（期四补丁 C）：

1. 检索**只认同指纹的块**——混着新旧向量检出来的东西无法解释；
2. 档位是 off 时，「全部重灌」**直接拒绝**，不能逐篇把状态改成"未启用"让人以为重灌成功了；
3. `3 = 未启用` 只在"从没过向量"的文档上出现，切档不回改历史的 `1 完成`。
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from app.core.db import session_scope
from app.core.errors import BadRequestError
from app.core.principal import Principal
from app.kb import providers
from app.models.kb import (
    EMBEDDING_DIM,
    VECTOR_DISABLED,
    VECTOR_DONE,
    KbChunk,
    KbDocument,
)
from app.services import settings as config_service
from app.services.kb import create_document, reembed_all, vector_stats
from httpx import AsyncClient
from sqlalchemy import select, text
from tests.conftest import auth_headers, login

pytestmark = pytest.mark.db

DOC = """# 制度

## 审批

采购申请先提交，再由部门主管审批，金额超过门槛要加二级审批。

## 收货

仓管按整单收货，收货后自动生成应付。
"""

PRINCIPAL = Principal(
    user_id=1,
    username="admin",
    real_name="系统管理员",
    dept_id=None,
    is_super=True,
    data_scope=1,
    menu_codes=frozenset(),
)


class FakeEmbedder:
    kind = "local"
    name = "fake-embed"
    dim = EMBEDDING_DIM

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.01] * self.dim for _ in texts]


@pytest.fixture(autouse=True)
async def _clean_kb_tables() -> AsyncIterator[None]:
    async with session_scope() as session:
        await session.execute(text("TRUNCATE kb_chunk, kb_document RESTART IDENTITY CASCADE"))
    yield
    # 用例会往 sys_config 写 kb.* 档位，跑完必须删干净：
    # 留着的话下一个用例会读到上一个用例的档位（dev 与 CI 的 .env 还不一样）
    async with session_scope() as session:
        await session.execute(text("DELETE FROM sys_config WHERE config_key LIKE 'kb.%'"))
    config_service.clear_cache()


async def _force_local_tier(monkeypatch: pytest.MonkeyPatch) -> None:
    """把生效档位定成 local（不依赖本机 .env，也不依赖真的装了 torch）。"""
    monkeypatch.setattr(providers, "local_embed_available", lambda: True)
    async with session_scope() as session:
        await config_service.upsert_config(
            session,
            key=providers.CONFIG_EMBED_PROVIDER,
            value="local",
            value_type="str",
            name="向量档位",
            group_code="kb",
            remark="用例",
            updated_by=0,
        )
        await session.commit()
    config_service.clear_cache()


async def _make_document(title: str) -> int:
    async with session_scope() as session:
        document, _ = await create_document(
            session,
            PRINCIPAL,
            title=title,
            category="policy",
            source_name=f"{title}.md",
            data=DOC.encode(),
        )
        await session.commit()
        return int(document.id)


async def test_reembed_all_fills_vectors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.kb.get_embedder", lambda _settings: FakeEmbedder())
    await _force_local_tier(monkeypatch)
    first = await _make_document("制度一")
    second = await _make_document("制度二")

    summary = await reembed_all()

    assert summary["total"] == 2
    assert summary["done"] == 2
    assert summary["disabled"] == 0
    assert summary["failed"] == 0

    async with session_scope() as session:
        fingerprints = {
            fingerprint
            for fingerprint in (
                (
                    await session.execute(
                        select(KbChunk.embedding_model).where(KbChunk.doc_id.in_([first, second]))
                    )
                )
                .scalars()
                .all()
            )
        }
    assert fingerprints == {"local:fake-embed"}


async def test_reembed_all_refuses_when_provider_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """档位 off 时逐篇跑只会把状态刷成"未启用"，用户会以为重灌成功了。"""
    await _make_document("制度一")
    monkeypatch.setattr(providers, "local_embed_available", lambda: False)
    async with session_scope() as session:
        await config_service.upsert_config(
            session,
            key=providers.CONFIG_EMBED_PROVIDER,
            value="off",
            value_type="str",
            name="向量档位",
            group_code="kb",
            remark="用例",
            updated_by=0,
        )
        await session.commit()
    config_service.clear_cache()

    with pytest.raises(BadRequestError) as excinfo:
        await reembed_all()
    assert "检索档位" in str(excinfo.value)


async def test_reembed_all_has_a_batch_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.kb.get_embedder", lambda _settings: FakeEmbedder())
    await _force_local_tier(monkeypatch)
    await _make_document("制度一")
    await _make_document("制度二")

    with pytest.raises(BadRequestError) as excinfo:
        await reembed_all(limit=1)
    assert "分批" in str(excinfo.value)


async def test_vector_stats_counts_disabled_separately() -> None:
    document_id = await _make_document("没启用向量的文档")
    async with session_scope() as session:
        document = await session.get(KbDocument, document_id)
        assert document is not None
        document.vector_status = VECTOR_DISABLED
        document.vector_error = "未启用向量化：向量档是 off"

    async with session_scope() as session:
        stats = await vector_stats(session, expected=None)

    assert stats.total == 1
    assert stats.unavailable == 1
    assert stats.failed == 0  # 关键：不把"没启用"算成失败
    assert stats.stale == 0  # 档位 off 时无从比对，也不该把已完成的说成过期


async def test_switching_to_off_does_not_rewrite_done_documents(
    client: AsyncClient, seeded: None
) -> None:
    """切到 off **不回改**历史的 `1 完成`：旧向量还在，切回同一档可以直接复用（D-028）。"""
    document_id = await _make_document("算过的文档")
    async with session_scope() as session:
        document = await session.get(KbDocument, document_id)
        assert document is not None
        document.vector_status = VECTOR_DONE

    await login(client, "admin")
    resp = await client.put(
        "/api/v1/settings/kb-providers",
        json={"embed_provider": "off", "rerank_provider": "", "fallback": True},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text

    async with session_scope() as session:
        document = await session.get(KbDocument, document_id)
        assert document is not None
        assert document.vector_status == VECTOR_DONE


async def test_search_only_uses_matching_fingerprint(monkeypatch: pytest.MonkeyPatch) -> None:
    """同一段话被两个模型各算一次：只认当前指纹那一份（D-028）。"""
    from app.kb.search import search

    monkeypatch.setattr("app.kb.search.get_embedder", lambda _settings: FakeEmbedder())
    monkeypatch.setattr("app.kb.search.get_reranker", lambda _settings: None)

    document_id = await _make_document("制度一")
    async with session_scope() as session:
        chunks = (
            (
                await session.execute(
                    select(KbChunk).where(KbChunk.doc_id == document_id).order_by(KbChunk.ordinal)
                )
            )
            .scalars()
            .all()
        )
        # 第 0 块用当前档算过，其余块留着"别的模型"的指纹
        for index, chunk in enumerate(chunks):
            chunk.embedding = [0.01] * EMBEDDING_DIM
            chunk.embedding_model = "local:fake-embed" if index == 0 else "remote:旧模型"
        document = await session.get(KbDocument, document_id)
        assert document is not None
        document.vector_status = VECTOR_DONE

    async with session_scope() as session:
        answer = await search(session, PRINCIPAL, "采购申请怎么审批")

    assert answer.hits, "至少该命中同指纹那一块"
    assert {hit.chunk_id for hit in answer.hits} <= {chunks[0].id}
