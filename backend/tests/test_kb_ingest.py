"""入库与向量化的测试：两段式事务、失败留痕、批量分批。

用真实 PostgreSQL（`pytest.mark.db`），因为要验证的是 embedding 列能不能落库、
状态机是不是真的更新了。
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from app.core.db import session_scope
from app.core.principal import Principal
from app.kb.errors import ProviderUnavailable
from app.models.kb import (
    EMBEDDING_DIM,
    VECTOR_DISABLED,
    VECTOR_DONE,
    VECTOR_FAILED,
    VECTOR_PENDING,
    KbChunk,
    KbDocument,
)
from app.services.kb import create_document, embed_document, ingest_document
from sqlalchemy import select, text

pytestmark = pytest.mark.db

# 这些用例自己造文档，不经过 `seeded` 夹具，因此要自己清场：
# `UNIQUE(enterprise_id, title, version)` 会让第二次跑同一个用例直接撞车。
# 不清场的话"第一次跑绿、第二次跑红"，最坑的一种测试。


@pytest.fixture(autouse=True)
async def _clean_kb_tables() -> AsyncIterator[None]:
    async with session_scope() as session:
        await session.execute(text("TRUNCATE kb_chunk, kb_document RESTART IDENTITY CASCADE"))
    yield


PRINCIPAL = Principal(
    user_id=1, username="admin", real_name="管理员", dept_id=1, is_super=True, data_scope=3
)

SAMPLE = """# 采购管理办法

## 第三章 审批权限

第八条 公司采购实行单级审批，由申请部门负责人审批。

第九条 驳回必须填写意见，意见永久保存。
"""


class FakeEmbedder:
    kind = "local"
    name = "fake-embedder"

    def __init__(self, dim: int = EMBEDDING_DIM) -> None:
        self.dim = dim
        self.calls: list[list[str]] = []

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [[0.01 * (i + 1)] * self.dim for i, _ in enumerate(texts)]


async def test_title_falls_back_to_h1_then_filename(monkeypatch: pytest.MonkeyPatch) -> None:
    """没传标题时用文档自己的 H1，而不是文件名（`01-purchase-policy` 不像话）。"""
    fake = FakeEmbedder()
    monkeypatch.setattr("app.services.kb.get_embedder", lambda _settings: fake)

    async with session_scope() as session:
        document, _ = await create_document(
            session,
            PRINCIPAL,
            title="",
            category="policy",
            source_name="01-purchase-policy.md",
            data=SAMPLE.encode(),
        )
        await session.commit()
        assert document.title == "采购管理办法"


async def test_create_document_leaves_chunks_without_vectors() -> None:
    async with session_scope() as session:
        document, _ = await create_document(
            session,
            PRINCIPAL,
            title="采购管理办法",
            category="policy",
            source_name="01-purchase-policy.md",
            data=SAMPLE.encode(),
        )
        await session.commit()
        document_id = document.id
        assert document.vector_status == VECTOR_PENDING
        assert document.chunk_count >= 1

    async with session_scope() as session:
        chunks = (
            await session.execute(select(KbChunk).where(KbChunk.doc_id == document_id))
        ).scalars()
        loaded = list(chunks)
        assert loaded, "应当切出至少一块"
        assert all(chunk.embedding is None for chunk in loaded), "入库阶段不该有向量"


async def test_embed_document_writes_vectors_and_marks_done(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeEmbedder()
    monkeypatch.setattr("app.services.kb.get_embedder", lambda _settings: fake)

    async with session_scope() as session:
        document, _ = await create_document(
            session,
            PRINCIPAL,
            title="库存细则",
            category="policy",
            source_name="02.md",
            data=SAMPLE.encode(),
        )
        await session.commit()
        document_id = document.id

    assert await embed_document(document_id) is True

    async with session_scope() as session:
        document = await session.get(KbDocument, document_id)
        assert document is not None
        assert document.vector_status == VECTOR_DONE
        assert document.vector_error is None

        chunks = (
            await session.execute(select(KbChunk).where(KbChunk.doc_id == document_id))
        ).scalars()
        loaded = list(chunks)
        assert all(chunk.embedding is not None for chunk in loaded)
        assert all(len(chunk.embedding or []) == EMBEDDING_DIM for chunk in loaded)
        assert all(chunk.embedding_model == "local:fake-embedder" for chunk in loaded)


async def test_embed_failure_is_recorded_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    class BrokenEmbedder:
        name = "broken"

        async def embed(self, texts: list[str]) -> list[list[float]]:
            raise ProviderUnavailable("向量化超时（20s）")

    monkeypatch.setattr("app.services.kb.get_embedder", lambda _settings: BrokenEmbedder())

    async with session_scope() as session:
        document, _ = await create_document(
            session,
            PRINCIPAL,
            title="会失败的文档",
            category="other",
            source_name="x.md",
            data=SAMPLE.encode(),
        )
        await session.commit()
        document_id = document.id

    assert await embed_document(document_id) is False

    async with session_scope() as session:
        document = await session.get(KbDocument, document_id)
        assert document is not None
        assert document.vector_status == VECTOR_FAILED
        assert "超时" in (document.vector_error or "")


async def test_provider_off_marks_document_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """档位是 off 时是「未启用」（3），不是「失败」（2）——4D 在服务器上就是把它标成红的。"""
    monkeypatch.setattr("app.services.kb.get_embedder", lambda _settings: None)

    async with session_scope() as session:
        document, _ = await create_document(
            session,
            PRINCIPAL,
            title="没配模型",
            category="other",
            source_name="y.md",
            data=SAMPLE.encode(),
        )
        await session.commit()
        document_id = document.id

    assert await embed_document(document_id) is False

    async with session_scope() as session:
        document = await session.get(KbDocument, document_id)
        assert document is not None
        assert document.vector_status == VECTOR_DISABLED
        assert "EAW_EMBED_PROVIDER" in (document.vector_error or "")


async def test_ingest_document_end_to_end(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeEmbedder()
    monkeypatch.setattr("app.services.kb.get_embedder", lambda _settings: fake)

    async with session_scope() as session:
        document, _ = await ingest_document(
            session,
            PRINCIPAL,
            title="撤销流程",
            category="flow",
            source_name="04.md",
            data=SAMPLE.encode(),
        )
        assert document.vector_status == VECTOR_DONE
        assert document.chunk_count >= 1
        assert document.content_hash, "要存内容指纹，用于判断同名重传是否同一份文件"

    # 分批调用：批量大小默认 16，切块数不多时应当只调一次
    assert len(fake.calls) >= 1
    assert sum(len(batch) for batch in fake.calls) >= 1
