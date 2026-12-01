"""知识库入库与向量化。

**两段式**：事务 A 落文档与切片（无向量）→ 关掉事务调模型 → 事务 B 回写向量与状态。
模型调用不进事务（plan §5 红线）；代价是"已入库、未向量化"的中间态可见，
所以用 `vector_status` 显式管。
"""

from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
from typing import Final

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.errors import BadRequestError
from app.core.logging import get_logger
from app.core.principal import Principal
from app.kb.chunking import build_chunks, document_title
from app.kb.embedding import get_embedder, provider_fingerprint
from app.kb.errors import DimensionMismatch, ProviderUnavailable
from app.kb.parsing import Block, parse_document, suffix_of
from app.kb.providers import KIND_OFF
from app.kb.providers import resolve as resolve_providers
from app.models.kb import (
    PERM_ALL,
    VECTOR_DISABLED,
    VECTOR_DONE,
    VECTOR_FAILED,
    VECTOR_PENDING,
    KbChunk,
    KbDocument,
)
from app.schemas.settings import VectorStatsOut

logger = get_logger(__name__)

# 一次「全部重灌」最多多少篇。超了报人话让用户分批，别让网关超时把问题变成"功能坏了"。
REEMBED_MAX_DOCUMENTS: Final = 50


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


async def _set_status(document_id: int, status: int, reason: str | None = None) -> None:
    async with session_scope() as session:
        document = await session.get(KbDocument, document_id)
        if document is None:
            return
        document.vector_status = status
        document.vector_error = reason[:255] if reason else None


async def _mark_failed(document_id: int, reason: str) -> None:
    await _set_status(document_id, VECTOR_FAILED, reason)


async def _mark_disabled(document_id: int, reason: str) -> None:
    """`3 = 未启用`：档位是 off（或降级到了 off），**不是**算失败（D-028）。"""
    await _set_status(document_id, VECTOR_DISABLED, reason)


async def embed_document(document_id: int) -> bool:
    """给一篇文档的所有切片补向量。成功返回 True。

    向量化失败**不抛异常**：文档还在，`vector_status=2` + 原因写清楚，
    用户重试或换 provider 后可以重灌。一份传错的文档不该让整批上传失败。

    三档状态要分清：`0` 正在算（也用于"重灌中"）/ `2` 算失败 / `3` 压根没启用。
    把"没启用"混进"失败"（4D 就是这么干的）会让服务器上一片虚假的红色失败。
    """
    settings = get_settings()

    # ---- 事务 A：只取文本，取完立刻结束 ----
    async with session_scope() as session:
        # 档位解析要读 sys_config（页面设置优先于 .env），就近在这个会话里做
        effective = await resolve_providers(session, settings)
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

    embedder = get_embedder(effective.settings)
    if embedder is None:
        # 把"为什么没启用"原文写进状态，页面照实显示（off / 降级 / 缺依赖 各不一样）
        reason = effective.embed.ready_reason or "向量档是 off（EAW_EMBED_PROVIDER=off）"
        async with session_scope() as session:
            existing = int(
                (
                    await session.execute(
                        select(func.count())
                        .select_from(KbChunk)
                        .where(KbChunk.doc_id == document_id, KbChunk.embedding.is_not(None))
                    )
                ).scalar_one()
            )
        if existing:
            # 旧向量还在：**不改状态**。标成"未启用"会把"切回同一档就能复用"这条信息抹掉
            logger.info("向量档未启用，保留旧向量不重算", extra={"doc_id": document_id})
            return False
        await _mark_disabled(document_id, f"未启用向量化：{reason}")
        return False

    # 标记"正在算"：重灌时页面状态列能立刻变成「重灌中」，进程中途挂掉也留得下痕迹
    await _set_status(document_id, VECTOR_PENDING)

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


async def vector_stats(session: AsyncSession, expected: str | None) -> VectorStatsOut:
    """按**当前生效指纹**统计文档的向量化分布，给设置页的检索档位卡片用。

    `expected` 是 `providers` 算出来的指纹（`kind:model`）。它是 `None`（当前 off）时
    无从比对，`stale` 恒 0——**不把"档位关着"说成"向量过期"**，那是两件事。

    一篇文档只要**有任何一块**向量不是当前指纹，就算"过期"：混着新旧向量的检索结果
    无法解释，宁可让它整篇不参与（检索层本来也按指纹过滤，见 D-028）。
    """
    docs = (
        await session.execute(
            select(KbDocument.id, KbDocument.vector_status).where(KbDocument.is_current.is_(True))
        )
    ).all()

    chunk_rows = (
        await session.execute(
            select(KbChunk.doc_id, KbChunk.embedding_model, func.count())
            .where(KbChunk.embedding_model.is_not(None))
            .group_by(KbChunk.doc_id, KbChunk.embedding_model)
        )
    ).all()
    fingerprints: dict[int, set[str]] = {}
    for doc_id, fingerprint, _count in chunk_rows:
        fingerprints.setdefault(doc_id, set()).add(str(fingerprint))

    done = stale = failed = pending = unavailable = 0
    for doc_id, status in docs:
        if status == VECTOR_DONE:
            seen = fingerprints.get(doc_id, set())
            if expected is not None and expected not in seen:
                stale += 1
            else:
                done += 1
        elif status == VECTOR_FAILED:
            failed += 1
        elif status == VECTOR_PENDING:
            pending += 1
        else:
            # 0/1/2 之外的取值 = 未启用（第 4 档 `3` 由期四补丁 C 引入，见 D-028）
            unavailable += 1

    return VectorStatsOut(
        fingerprint=expected,
        total=len(docs),
        done=done,
        stale=stale,
        failed=failed,
        pending=pending,
        unavailable=unavailable,
    )


async def reembed_all(*, limit: int = REEMBED_MAX_DOCUMENTS) -> dict[str, int]:
    """把所有**当前版本**文档重灌一遍向量。

    同步、逐篇（每篇 `embed_document` 自己开事务、自己算）——不排队、不建任务表：
    这套演示机的语料是个位数篇，排队反而多一套要解释的状态机。

    上限存在的理由：一次请求要跑完所有文档，几十篇 × 每篇几秒会把网关超时读成"功能坏了"。
    超了直接报人话，让用户分批（前端确认框里也写了这一条）。

    **档位是 off 时直接拒绝**：那种情况下逐篇跑只会把状态改成"未启用"，用户会以为重灌成功了。
    """
    async with session_scope() as session:
        effective = await resolve_providers(session, get_settings())
    if effective.embed.effective == KIND_OFF:
        raise BadRequestError(
            "当前向量档是 off"
            f"（{effective.embed.ready_reason or '未启用'}），重灌不会有结果；"
            "先到「设置 → 检索档位」切到 local 或 remote"
        )

    async with session_scope() as session:
        ids = list(
            (
                await session.execute(
                    select(KbDocument.id)
                    .where(KbDocument.is_current.is_(True))
                    .order_by(KbDocument.id)
                    .limit(limit + 1)
                )
            )
            .scalars()
            .all()
        )

    if len(ids) > limit:
        raise BadRequestError(
            f"当前版本文档超过 {limit} 篇，一次重灌跑不完（网关会超时）；请先按分类分批重灌"
        )

    for document_id in ids:
        await embed_document(document_id)

    # 结果按**最终状态**统计：`未启用` 与 `失败` 必须分开报，否则服务器上又变成一片红
    counts: dict[int, int] = {}
    if ids:
        async with session_scope() as session:
            rows = (
                await session.execute(
                    select(KbDocument.vector_status, func.count())
                    .where(KbDocument.id.in_(ids))
                    .group_by(KbDocument.vector_status)
                )
            ).all()
        counts = {int(status): int(count) for status, count in rows}

    return {
        "total": len(ids),
        "done": counts.get(VECTOR_DONE, 0),
        "failed": counts.get(VECTOR_FAILED, 0),
        "disabled": counts.get(VECTOR_DISABLED, 0),
        "pending": counts.get(VECTOR_PENDING, 0),
    }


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


async def restore_version(session: AsyncSession, document_id: int) -> KbDocument | None:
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
