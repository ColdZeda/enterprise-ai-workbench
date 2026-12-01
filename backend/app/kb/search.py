"""检索与问答：召回 → 精排 → 阈值判拒。

召回负责别漏，精排负责排对，阈值负责该拒就拒——分不够时 `answer=None`，宁可不答也不编。
降级链：向量不可用退字符二元组关键词检索，精排不可用退回余弦顺序，都在 `degraded` 里标出来。
**没有可信的精排分就不出断言式回答**（`rerank_unavailable`）：拒答是安全属性，降级只会更保守。
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.principal import Principal
from app.kb import providers
from app.kb.embedding import EmbeddingProvider, get_embedder, provider_fingerprint
from app.kb.errors import DimensionMismatch, ProviderUnavailable
from app.kb.rerank import get_reranker
from app.models.kb import PERM_ALL, PERM_DEPT, KbChunk, KbDocument

logger = get_logger(__name__)

# 关键词降级时最多扫多少块。语料上千后要换成 true 全文索引，别在这里硬扛。
KEYWORD_SCAN_LIMIT = 5000


@dataclass(frozen=True, slots=True)
class Hit:
    chunk_id: int
    doc_id: int
    doc_title: str
    section_path: str
    text: str
    score: float


@dataclass(frozen=True, slots=True)
class Answer:
    question: str
    answer: str | None
    hits: tuple[Hit, ...] = field(default_factory=tuple)
    rejected: bool = False
    # no_provider / no_hits / low_score / vector_failed / provider_mismatch /
    # no_reranker / rerank_unavailable
    reason: str | None = None
    degraded: tuple[str, ...] = field(default_factory=tuple)


def bigrams(text: str) -> set[str]:
    """中文按字符二元组切。不装分词器也能做粗糙关键词检索，够 `off` 档演示用。"""
    stripped = "".join(ch for ch in text if ch.strip())
    return {stripped[i : i + 2] for i in range(len(stripped) - 1)}


def keyword_score(question: str, text: str) -> float:
    """问题里的二元组有多大比例出现在文本里。0–1，不依赖任何分词库。"""
    asked = bigrams(question)
    if not asked:
        return 0.0
    return len(asked & bigrams(text)) / len(asked)


def _visible(statement: Select[Any], principal: Principal) -> Select[Any]:
    """文档可见范围：全员 / 本部门。

    **`role` 档暂不生效**（`Principal` 里没有角色 id 集合），这类文档对所有人都不可见——
    宁可看不到，也不能越权看到。要做的话得先给 Principal 补 role_ids。

    只检索 `is_current` 的版本：旧版本可以回滚查看，但不参与问答，否则同一段话会出现两个出处。
    """
    statement = statement.where(KbDocument.is_current.is_(True))
    if principal.sees_all:
        return statement
    dept_id = principal.dept_id
    allowed = KbDocument.perm_scope == PERM_ALL
    if dept_id is not None:
        allowed = allowed | (
            (KbDocument.perm_scope == PERM_DEPT) & KbDocument.perm_targets.contains([dept_id])
        )
    return statement.where(allowed)


async def _recall_by_vector(
    session: AsyncSession,
    principal: Principal,
    question: str,
    *,
    recall_k: int,
    embedder: EmbeddingProvider,
    fingerprint: str,
) -> list[Hit]:
    vector = (await embedder.embed([question]))[0]

    distance = KbChunk.embedding.cosine_distance(vector).label("distance")
    statement = (
        select(
            KbChunk.id,
            KbChunk.doc_id,
            KbDocument.title,
            KbChunk.section_path,
            KbChunk.text,
            distance,
        )
        .join(KbDocument, KbDocument.id == KbChunk.doc_id)
        .where(KbChunk.embedding.is_not(None), KbChunk.embedding_model == fingerprint)
    )
    statement = _visible(statement, principal).order_by(distance).limit(recall_k)

    rows = (await session.execute(statement)).all()
    # 余弦距离 → 相似度分，只为排序可读；真正的判据在精排之后
    return [
        Hit(
            chunk_id=row[0],
            doc_id=row[1],
            doc_title=row[2],
            section_path=row[3],
            text=row[4],
            score=round(1.0 - float(row[5]), 4),
        )
        for row in rows
    ]


async def _recall_by_keyword(
    session: AsyncSession, principal: Principal, question: str, *, recall_k: int
) -> list[Hit]:
    statement = _visible(
        select(KbChunk.id, KbChunk.doc_id, KbDocument.title, KbChunk.section_path, KbChunk.text)
        .join(KbDocument, KbDocument.id == KbChunk.doc_id)
        .limit(KEYWORD_SCAN_LIMIT),
        principal,
    )
    rows = (await session.execute(statement)).all()
    scored = [
        (
            keyword_score(question, row[4]),
            Hit(
                chunk_id=row[0],
                doc_id=row[1],
                doc_title=row[2],
                section_path=row[3],
                text=row[4],
                score=0.0,
            ),
        )
        for row in rows
    ]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [replace(hit, score=round(score, 4)) for score, hit in scored[:recall_k] if score > 0]


async def _stale_vector_count(session: AsyncSession, principal: Principal, fingerprint: str) -> int:
    """数一下"别的 provider 算出来的向量"有多少块。

    用来区分两件完全不同的事：库里真的没这东西（`no_hits`），还是换了向量模型、旧向量用不了
    （`provider_mismatch`）。后者要告诉用户去重灌，而不是报"没有相关内容"。
    """
    statement = _visible(
        select(func.count())
        .select_from(KbChunk)
        .join(KbDocument, KbDocument.id == KbChunk.doc_id)
        .where(KbChunk.embedding.is_not(None), KbChunk.embedding_model != fingerprint),
        principal,
    )
    return int((await session.execute(statement)).scalar_one() or 0)


async def search(
    session: AsyncSession,
    principal: Principal,
    question: str,
    settings: Settings | None = None,
) -> Answer:
    """检索并判定要不要答。**不调大模型**——先把"引用对不对、该不该拒"做对。"""
    conf = settings or get_settings()
    question = question.strip()
    if not question:
        return Answer(question=question, answer=None, rejected=True, reason="no_hits")

    # 唯一解析点：页面设置 → .env → 能力检测 → 降级（`app/kb/providers.py`）。
    # 之后一律用生效值，**不要再读 conf.embed_provider / rerank_provider**。
    conf = (await providers.resolve(session, conf)).settings

    degraded: list[str] = []
    embedder = get_embedder(conf)

    if embedder is None:
        degraded.append("no_provider")
        hits = await _recall_by_keyword(session, principal, question, recall_k=conf.kb_recall_k)
        reason = "no_provider"
    else:
        fingerprint = provider_fingerprint(embedder)
        try:
            hits = await _recall_by_vector(
                session,
                principal,
                question,
                recall_k=conf.kb_recall_k,
                embedder=embedder,
                fingerprint=fingerprint,
            )
            reason = None
            if not hits and await _stale_vector_count(session, principal, fingerprint):
                degraded.append("provider_mismatch")
                reason = "provider_mismatch"
        except (ProviderUnavailable, DimensionMismatch) as exc:
            logger.warning("向量召回失败，退关键词检索", extra={"reason": str(exc)})
            degraded.append("vector_failed")
            hits = await _recall_by_keyword(session, principal, question, recall_k=conf.kb_recall_k)
            reason = "vector_failed"

    if not hits:
        return Answer(
            question=question,
            answer=None,
            rejected=True,
            reason=reason or "no_hits",
            degraded=tuple(degraded),
        )

    reranker = get_reranker(conf)
    gated = False
    if reranker is not None:
        candidates = hits[: conf.rerank_top_n]
        try:
            scores = await reranker.score(question, [hit.text for hit in candidates])
            reranked = [
                replace(hit, score=round(float(score), 4))
                for hit, score in zip(candidates, scores, strict=True)
            ]
            hits = sorted(reranked, key=lambda hit: hit.score, reverse=True)
            gated = True
        except ProviderUnavailable as exc:
            logger.warning("精排失败，只列候选不判拒", extra={"reason": str(exc)})
            degraded.append("rerank_failed")
    else:
        degraded.append("no_reranker")

    # 没有可信的精排分就不下结论：余弦 / 关键词分的量纲和概率不是一回事，拿它判拒答会两头错
    if not gated:
        return Answer(
            question=question,
            answer=None,
            hits=tuple(hits[: conf.kb_top_k]),
            rejected=True,
            reason="rerank_unavailable" if reranker is not None else "no_reranker",
            degraded=tuple(degraded),
        )

    best = hits[0]
    if best.score < conf.kb_answer_min_score:
        # 拒答也把候选带回去：排查时第一句要问的是"召回没中"还是"分数不够"
        return Answer(
            question=question,
            answer=None,
            hits=tuple(hits[: conf.kb_top_k]),
            rejected=True,
            reason="low_score",
            degraded=tuple(degraded),
        )

    # 只有过线的才算"依据"，把 0.07 那种也列出来会误导
    passed = [hit for hit in hits if hit.score >= conf.kb_answer_min_score]
    top = (passed or hits)[: conf.kb_top_k]

    return Answer(
        question=question,
        answer=_compose(top[0]),
        hits=tuple(top),
        rejected=False,
        reason=reason,
        degraded=tuple(degraded),
    )


def _section_of(hit: Hit) -> str:
    """章节路径去掉与文档标题重复的第一段（"X > 二、…" → "二、…"）。"""
    parts = [part for part in hit.section_path.split(" > ") if part]
    if parts and parts[0] == hit.doc_title:
        parts = parts[1:]
    return " > ".join(parts)


def _compose(hit: Hit) -> str:
    """抽取式回答：原文照给，配出处。不编、不改写。"""
    section = _section_of(hit)
    where = "《" + hit.doc_title + "》" + (f" {section}" if section else "")
    return f"根据 {where}：\n\n{hit.text}"
