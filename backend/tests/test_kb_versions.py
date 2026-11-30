"""版本恢复的测试：重传生成新版本、内容没变不造版本、回滚只影响 is_current。"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from app.core.db import session_scope
from app.core.principal import Principal
from app.models.kb import EMBEDDING_DIM, VECTOR_DONE, KbChunk, KbDocument
from app.services.kb import create_document, embed_document, restore_version
from sqlalchemy import select, text

pytestmark = pytest.mark.db

PRINCIPAL = Principal(
    user_id=1, username="admin", real_name="管理员", dept_id=1, is_super=True, data_scope=3
)

V1 = """# 采购管理办法

## 第三章 审批权限

第八条 公司采购实行单级审批，由申请部门负责人审批。
""".encode()

V2 = """# 采购管理办法

## 第三章 审批权限

第八条 公司采购实行两级审批：部门负责人初审，分管副总终审。
""".encode()


class FakeEmbedder:
    kind = "local"
    name = "fake-embedder"

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.01] * EMBEDDING_DIM for _ in texts]


@pytest.fixture(autouse=True)
async def _clean_kb_tables() -> AsyncIterator[None]:
    async with session_scope() as session:
        await session.execute(text("TRUNCATE kb_chunk, kb_document RESTART IDENTITY CASCADE"))
    yield


async def _upload(data: bytes) -> tuple[int, bool]:
    async with session_scope() as session:
        document, created = await create_document(
            session,
            PRINCIPAL,
            title="",
            category="policy",
            source_name="01-purchase-policy.md",
            data=data,
        )
        await session.commit()
        return document.id, created


async def test_reupload_creates_new_version_and_retires_old() -> None:
    first_id, first_created = await _upload(V1)
    assert first_created is True

    second_id, second_created = await _upload(V2)
    assert second_created is True
    assert second_id != first_id

    async with session_scope() as session:
        first = await session.get(KbDocument, first_id)
        second = await session.get(KbDocument, second_id)
        assert first is not None and second is not None
        assert first.version == 1 and second.version == 2
        assert second.is_current is True
        assert first.is_current is False, "旧版本要退位，但仍可查"


async def test_reupload_same_content_does_not_create_version() -> None:
    first_id, _ = await _upload(V1)
    again_id, created = await _upload(V1)

    assert created is False, "内容没变就不该制造新版本"
    assert again_id == first_id

    async with session_scope() as session:
        rows = (await session.execute(select(KbDocument))).scalars().all()
        assert len(rows) == 1


async def test_restore_flips_current_version() -> None:
    first_id, _ = await _upload(V1)
    second_id, _ = await _upload(V2)

    async with session_scope() as session:
        restored = await restore_version(session, first_id)
        assert restored is not None
        await session.commit()

    async with session_scope() as session:
        first = await session.get(KbDocument, first_id)
        second = await session.get(KbDocument, second_id)
        assert first is not None and second is not None
        assert first.is_current is True
        assert second.is_current is False, "回滚之后只能有一个当前版本"


async def test_old_version_keeps_its_own_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    """回滚不该重建切片——每个版本有自己的切片，切回去就是它自己那套。"""
    monkeypatch.setattr("app.services.kb.get_embedder", lambda _settings: FakeEmbedder())

    first_id, _ = await _upload(V1)
    await embed_document(first_id)
    second_id, _ = await _upload(V2)
    await embed_document(second_id)

    async with session_scope() as session:
        first_chunks = (
            await session.execute(select(KbChunk).where(KbChunk.doc_id == first_id))
        ).scalars()
        second_chunks = (
            await session.execute(select(KbChunk).where(KbChunk.doc_id == second_id))
        ).scalars()

        first_text = " ".join(chunk.text for chunk in first_chunks)
        second_text = " ".join(chunk.text for chunk in second_chunks)

    assert "单级审批" in first_text and "两级审批" not in first_text
    assert "两级审批" in second_text

    async with session_scope() as session:
        document = await session.get(KbDocument, second_id)
        assert document is not None
        assert document.vector_status == VECTOR_DONE
