"""知识库入库与向量化。

**两段式**：事务 A 落文档与切片（无向量）→ 关掉事务调模型 → 事务 B 回写向量与状态。
模型调用不进事务（plan §5 红线）；代价是"已入库、未向量化"的中间态可见，
所以用 `vector_status` 显式管。
"""

from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.logging import get_logger
from app.core.principal import Principal
from app.kb.chunking import build_chunks, document_title
from app.kb.embedding import get_embedder, provider_fingerprint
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
) -> tuple[KbDocument, bool]:
    """解析 + 切片 + 落库。**不含向量化**，向量由 `embed_document` 补。

    同名文档重传的处理：内容哈希没变就**不新增版本**（返回现有版本），
    变了则版本 +1、旧版置 `is_current=false`。旧版仍然只读可查，可以回滚。

    `ParseError` 会直接抛给调用方（4xx）——"文件根本解析不了"是用户的输入问题，
    不该悄悄记成一条失败的文档。
    """
    blocks = parse_document(source_name, data)
    chunks = build_chunks(blocks)
    if not chunks:
        raise ProviderUnavailable("解析后没有任何可用切片，文件可能是空的或是纯图片")

    # 没给标题就用文档自己的 H1，再退回文件名（文件名叫 01-purchase-policy 不好看）
    resolved_title = title.strip() or document_title(blocks[0].text, source_name.rsplit(".", 1)[0])
    digest = sha256(data).hexdigest()

    previous = (
        await session.execute(
            select(KbDocument)
            .where(KbDocument.title == resolved_title)
            .order_by(KbDocument.version.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    if previous is not None and previous.content_hash == digest and previous.is_current:
        return previous, False  # 内容没变，不制造新版本

    version = 1 if previous is None else previous.version + 1
    if previous is not None:
        await session.execute(
            update(KbDocument).where(KbDocument.title == resolved_title).values(is_current=False)
        )

    document = KbDocument(
        category=category,
        title=resolved_title,
        source_name=source_name,
        content_type=suffix_of(source_name).lstrip("."),
        file_size=len(data),
        content=_full_text(blocks),
        content_hash=digest,
        vector_status=VECTOR_PENDING,
        chunk_count=len(chunks),
        perm_scope=perm_scope,
        perm_targets=perm_targets or [],
        version=version,
        is_current=True,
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
    return document, True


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
    fingerprint = provider_fingerprint(embedder)
    now = datetime.now(UTC)
    async with session_scope() as session:
        for chunk_id, vector in zip(chunk_ids, vectors, strict=True):
            chunk = await session.get(KbChunk, chunk_id)
            if chunk is not None:
                chunk.embedding = vector
                chunk.embedding_model = fingerprint
                chunk.embedded_at = now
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
) -> tuple[KbDocument, bool]:
    """上传入口：落库 + 向量化。`session` 只用于事务 A，向量化自己开事务。

    返回 `(文档, 是否新建了版本)`；内容没变时复用现有版本、不重灌向量。
    """
    document, created = await create_document(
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
    if not created:
        return document, False

    # 先把文档本身提交掉，再去做模型调用；否则向量化期间文档一直不可见
    await session.commit()
    await embed_document(document_id)

    refreshed = await session.get(KbDocument, document_id)
    assert refreshed is not None
    # 向量化是在**别的会话**里回写的，本会话里的实例还是旧快照，必须显式刷新
    await session.refresh(refreshed)
    return refreshed, True


async def restore_version(
    session: AsyncSession, document_id: int
) -> KbDocument | None:
    """把指定版本恢复为当前版本：同名的其他版本一律 `is_current=false`。

    切片不重建、向量不重算——每个版本有自己的切片，切回来就是它自己那套。
    """
    target = await session.get(KbDocument, document_id)
    if target is None:
        return None
    await session.execute(
        update(KbDocument).where(KbDocument.title == target.title).values(is_current=False)
    )
    target.is_current = True
    await session.flush()
    return target
