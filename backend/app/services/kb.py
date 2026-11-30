"""知识库入库与向量化。

**两段式，不是一段事务**：

1. 事务 A：解析 → 切片 → 落 `kb_document` + `kb_chunk`（此时向量全为 NULL）
2. **关掉事务**，调向量模型（几百毫秒到几秒，可能超时、可能没有 provider）
3. 事务 B：回写 `embedding` + `vector_status`

为什么不能一口气干完：模型调用放在事务里会长时间持锁，几百块的批量 embedding
足以把连接池和行锁全占住（plan §5 红线：模型调用不在事务内）。

代价是"文档已入库、还没向量化"这个中间态**对外可见**。所以 `vector_status` 必须是
显式状态（0 待 / 1 完成 / 2 失败）——假装它能一步到位，出问题时就查不出来。
"""

from __future__ import annotations

from hashlib import sha256

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.logging import get_logger
from app.core.principal import Principal
from app.kb.chunking import build_chunks
from app.kb.embedding import get_embedder
from app.kb.errors import DimensionMismatch, ProviderUnavailable
from app.kb.parsing import Block, parse_document, suffix_of
from app.models.kb import (
    PERM_ALL,
    VECTOR_DONE,
    VECTOR_FAILED,
    VECTOR_PENDING,
    KbChunk,
    KbDocument,
)

logger = get_logger(__name__)


def _full_text(blocks: list[Block]) -> str:
    return "\n\n".join(block.text for block in blocks)


async def create_document(
    session: AsyncSession,
    principal: Principal,
    *,
    title: str,
    category: str,
    source_name: str,
    data: bytes,
    perm_scope: str = PERM_ALL,
    perm_targets: list[int] | None = None,
) -> KbDocument:
    """解析 + 切片 + 落库。**不含向量化**，向量由 `embed_document` 补。

    `ParseError` 会直接抛给调用方（4xx），因为"文件根本解析不了"是用户的输入问题，
    不是系统故障，不该悄悄记成一条失败的文档。
    """
    blocks = parse_document(source_name, data)
    chunks = build_chunks(blocks)
    if not chunks:
        raise ProviderUnavailable("解析后没有任何可用切片，文件可能是空的或是纯图片")

    document = KbDocument(
        category=category,
        title=title,
        source_name=source_name,
        content_type=suffix_of(source_name).lstrip("."),
        file_size=len(data),
        content=_full_text(blocks),
        content_hash=sha256(data).hexdigest(),
        vector_status=VECTOR_PENDING,
        chunk_count=len(chunks),
        perm_scope=perm_scope,
        perm_targets=perm_targets or [],
        created_by=principal.user_id,
    )
    session.add(document)
    await session.flush()

    session.add_all(
        [
            KbChunk(
                doc_id=document.id,
                ordinal=chunk.ordinal,
                section_path=chunk.section_path,
                text=chunk.text,
            )
            for chunk in chunks
        ]
    )
    return document


async def _mark_failed(document_id: int, reason: str) -> None:
    async with session_scope() as session:
        document = await session.get(KbDocument, document_id)
        if document is None:
            return
        document.vector_status = VECTOR_FAILED
        document.vector_error = reason[:255]


async def embed_document(document_id: int) -> bool:
    """给一篇文档的所有切片补向量。成功返回 True。

    向量化失败**不抛异常**：文档还在，`vector_status=2` + 原因写清楚，
    用户重试或换 provider 后可以重灌。一份传错的文档不该让整批上传失败。
    """
    settings = get_settings()
    embedder = get_embedder(settings)

    # ---- 事务 A：只取文本，取完立刻结束 ----
    async with session_scope() as session:
        document = await session.get(KbDocument, document_id)
        if document is None:
            return False
        rows = (
            await session.execute(
                select(KbChunk.id, KbChunk.text)
                .where(KbChunk.doc_id == document_id)
                .order_by(KbChunk.ordinal)
            )
        ).all()

    if not rows:
        await _mark_failed(document_id, "文档没有切片，请重新上传")
        return False

    if embedder is None:
        await _mark_failed(document_id, "未配置向量化 provider（EAW_EMBED_PROVIDER=off）")
        return False

    chunk_ids = [row[0] for row in rows]
    texts = [row[1] for row in rows]

    # ---- 模型调用：事务已结束 ----
    try:
        vectors: list[list[float]] = []
        batch = settings.embed_batch_size
        for start in range(0, len(texts), batch):
            vectors.extend(await embedder.embed(texts[start : start + batch]))
    except (ProviderUnavailable, DimensionMismatch) as exc:
        logger.warning("向量化失败", extra={"doc_id": document_id, "reason": str(exc)})
        await _mark_failed(document_id, str(exc))
        return False

    if len(vectors) != len(chunk_ids):
        await _mark_failed(document_id, f"向量条数不匹配：{len(vectors)} != {len(chunk_ids)}")
        return False

    # ---- 事务 B：回写 ----
    async with session_scope() as session:
        for chunk_id, vector in zip(chunk_ids, vectors, strict=True):
            chunk = await session.get(KbChunk, chunk_id)
            if chunk is not None:
                chunk.embedding = vector
                chunk.embedding_model = embedder.name
        document = await session.get(KbDocument, document_id)
        if document is not None:
            document.vector_status = VECTOR_DONE
            document.vector_error = None
            document.chunk_count = len(chunk_ids)

    return True


async def ingest_document(
    session: AsyncSession,
    principal: Principal,
    *,
    title: str,
    category: str,
    source_name: str,
    data: bytes,
    perm_scope: str = PERM_ALL,
    perm_targets: list[int] | None = None,
) -> KbDocument:
    """上传入口：落库 + 向量化。`session` 只用于事务 A，向量化自己开事务。"""
    document = await create_document(
        session,
        principal,
        title=title,
        category=category,
        source_name=source_name,
        data=data,
        perm_scope=perm_scope,
        perm_targets=perm_targets,
    )
    document_id = document.id
    # 先把文档本身提交掉，再去做模型调用；否则向量化期间文档一直不可见
    await session.commit()
    await embed_document(document_id)

    refreshed = await session.get(KbDocument, document_id)
    assert refreshed is not None
    # 向量化是在**别的会话**里回写的，本会话里的实例还是旧快照，必须显式刷新
    await session.refresh(refreshed)
    return refreshed
