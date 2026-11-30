"""检索与问答：召回 → 精排 → 阈值判拒答 → 带引用的答案。

三段各自的职责，别混：

| 阶段 | 负责 | 失败时的表现 |
|---|---|---|
| 召回（向量 or 关键词） | **别漏** | 一条没有 → 直接拒答 |
| 精排 | **排对** | provider 不可用 → 用召回顺序，标记"未精排" |
| 阈值 | **该拒就拒** | 分不够 → `rejected=True`，**不给答案** |

拒答是这一版的核心验收项，所以宁可拒过头，也不要编。`answer` 为 None 时前端显示
"知识库里没有相关内容"，而不是硬答。

降级链：向量不可用 → 字符二元组关键词检索（中文没有空格，装 jieba + tsvector 是下一版的事）；
精排不可用 → 按余弦距离排。任何一环降级都在 `degraded` 里说明，前端要显示出来。
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.principal import Principal
from app.kb.embedding import EmbeddingProvider, get_embedder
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
    # no_provider / low_score / no_hits / no_permission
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
    """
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
        .where(KbChunk.embedding.is_not(None), KbChunk.embedding_model == embedder.name)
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

    degraded: list[str] = []
    embedder = get_embedder(conf)

    if embedder is None:
        degraded.append("no_provider")
        hits = await _recall_by_keyword(session, principal, question, recall_k=conf.kb_recall_k)
        reason = "no_provider"
    else:
        try:
            hits = await _recall_by_vector(
                session, principal, question, recall_k=conf.kb_recall_k, embedder=embedder
            )
            reason = None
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
    if reranker is not None:
        candidates = hits[: conf.rerank_top_n]
        try:
            scores = await reranker.score(question, [hit.text for hit in candidates])
            reranked = [
                replace(hit, score=round(float(score), 4))
                for hit, score in zip(candidates, scores, strict=True)
            ]
            hits = sorted(reranked, key=lambda hit: hit.score, reverse=True)
        except ProviderUnavailable as exc:
            logger.warning("精排失败，按召回顺序返回", extra={"reason": str(exc)})
            degraded.append("rerank_failed")
    else:
        degraded.append("no_reranker")

    best = hits[0]
    top = hits[: conf.kb_top_k]
    # 没有精排时分数是余弦相似度，量纲和精排概率不同，不能拿同一个阈值判
    if reranker is not None and "rerank_failed" not in degraded:
        if best.score < conf.kb_answer_min_score:
            # 拒答也把候选带回去：排查时第一句要问的是"召回没中"还是"分数不够"
            return Answer(
                question=question,
                answer=None,
                hits=tuple(top),
                rejected=True,
                reason="low_score",
                degraded=tuple(degraded),
            )
    elif best.score <= 0:
        return Answer(
            question=question,
            answer=None,
            hits=tuple(top),
            rejected=True,
            reason="low_score",
            degraded=tuple(degraded),
        )

    return Answer(
        question=question,
        answer=_compose(top[0]),
        hits=tuple(top),
        rejected=False,
        reason=reason,
        degraded=tuple(degraded),
    )


def _compose(hit: Hit) -> str:
    """抽取式回答：原文照给，配出处。不编、不改写。

    这样做的好处是"图上能指到哪一段"这件事永远不会说谎；
    接大模型改写是后面的事（要过 `ai/gateway`，还得带引用校验）。
    """
    where = "《" + hit.doc_title + "》"
    if hit.section_path:
        where += " " + hit.section_path
    return f"根据 {where}：\n\n{hit.text}"
