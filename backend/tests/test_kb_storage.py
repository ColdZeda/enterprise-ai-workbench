"""知识库表的落库测试：向量往返、余弦排序、级联删除、唯一约束。

这些用真实 PostgreSQL 跑（`pytest.mark.db`），因为要验证的正是 **pgvector 的行为**
和 DDL 约束——用 SQLite 或 mock 测不出来。
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from app.core.db import session_scope
from app.models.kb import (
    CATEGORY_POLICY,
    EMBEDDING_DIM,
    VECTOR_DONE,
    KbChunk,
    KbDocument,
)
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.db

# 自己清场：这些用例不经过 `seeded` 夹具，而 `UNIQUE(enterprise_id, title, version)`
# 会让第二次跑同一用例撞车（"第一次绿、第二次红"是最坑的测试）


@pytest.fixture(autouse=True)
async def _clean_kb_tables() -> AsyncIterator[None]:
    async with session_scope() as session:
        await session.execute(text("TRUNCATE kb_chunk, kb_document RESTART IDENTITY CASCADE"))
    yield


def _vector(hot_index: int) -> list[float]:
    """造一个 1024 维向量：第 hot_index 位是 1，其余是 0。余弦距离只由这一位决定。"""
    vector = [0.0] * EMBEDDING_DIM
    vector[hot_index] = 1.0
    return vector


async def test_document_and_chunk_roundtrip() -> None:
    async with session_scope() as session:
        document = KbDocument(
            category=CATEGORY_POLICY,
            title="采购管理办法",
            source_name="01-purchase-policy.md",
            content_type="md",
            content="# 采购管理办法\n\n第八条 单级审批。",
            content_hash="abc123",
            vector_status=VECTOR_DONE,
            chunk_count=2,
        )
        session.add(document)
        await session.flush()

        session.add_all(
            [
                KbChunk(
                    doc_id=document.id,
                    ordinal=0,
                    section_path="采购管理办法 > 第三章 审批权限",
                    text="第八条 公司采购实行单级审批。",
                    embedding=_vector(0),
                    embedding_model="bge-m3",
                ),
                KbChunk(
                    doc_id=document.id,
                    ordinal=1,
                    section_path="采购管理办法 > 第四章 收货",
                    text="第十二条 收货实行整单验收。",
                    embedding=_vector(1),
                    embedding_model="bge-m3",
                ),
            ]
        )
        await session.commit()
        document_id = document.id

    async with session_scope() as session:
        chunks = (
            await session.execute(
                select(KbChunk).where(KbChunk.doc_id == document_id).order_by(KbChunk.ordinal)
            )
        ).scalars()
        loaded = list(chunks)

        assert len(loaded) == 2
        assert loaded[0].section_path == "采购管理办法 > 第三章 审批权限"
        # 往返之后维度不变——这条塌了说明 vector(1024) 与实际模型不一致
        assert loaded[0].embedding is not None
        assert len(loaded[0].embedding) == EMBEDDING_DIM
        assert loaded[0].embedding_model == "bge-m3"

        # 余弦距离排序：查询向量命中第 1 位，应当把 ordinal=1 排在前面
        query = _vector(1)
        nearest = (
            await session.execute(
                select(KbChunk.ordinal)
                .where(KbChunk.doc_id == document_id)
                .order_by(KbChunk.embedding.cosine_distance(query))
            )
        ).scalars()
        assert list(nearest) == [1, 0]


async def test_chunks_are_deleted_with_document() -> None:
    async with session_scope() as session:
        document = KbDocument(title="待删文档", source_name="x.md", content="正文", chunk_count=1)
        session.add(document)
        await session.flush()
        session.add(KbChunk(doc_id=document.id, ordinal=0, text="一段正文", embedding=_vector(5)))
        await session.commit()
        document_id = document.id

    async with session_scope() as session:
        await session.execute(delete(KbDocument).where(KbDocument.id == document_id))
        await session.commit()

    async with session_scope() as session:
        left = (
            await session.execute(select(KbChunk).where(KbChunk.doc_id == document_id))
        ).scalars()
        assert list(left) == [], "文档删掉后切片必须跟着走（ondelete=CASCADE）"


async def test_duplicate_ordinal_in_same_document_is_rejected() -> None:
    async with session_scope() as session:
        document = KbDocument(title="重复序号", source_name="y.md", content="正文")
        session.add(document)
        await session.flush()
        session.add(KbChunk(doc_id=document.id, ordinal=0, text="第一段"))
        await session.commit()
        document_id = document.id

    with pytest.raises(IntegrityError):
        async with session_scope() as session:
            session.add(KbChunk(doc_id=document_id, ordinal=0, text="重复的同一序号"))
            await session.commit()


async def test_invalid_category_is_rejected_by_check_constraint() -> None:
    with pytest.raises(IntegrityError):
        async with session_scope() as session:
            session.add(KbDocument(title="坏分类", source_name="z.md", category="不存在的分类"))
            await session.commit()
