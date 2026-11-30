"""检索与拒答的测试：召回顺序、阈值拒答、关键词降级、文档可见范围。

用真实 PostgreSQL（pgvector 的余弦距离排序没法用 mock 验证），
向量和精排都用假 provider——**测的是编排逻辑，不是模型质量**（模型质量由探针测）。
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from app.core.config import Settings
from app.core.db import session_scope
from app.core.principal import Principal
from app.kb.search import Answer, bigrams, keyword_score, search
from app.models.kb import EMBEDDING_DIM, KbChunk, KbDocument
from sqlalchemy import text

pytestmark = pytest.mark.db

ADMIN = Principal(
    user_id=1, username="admin", real_name="管理员", dept_id=1, is_super=True, data_scope=3
)
SALES = Principal(
    user_id=2,
    username="sales01",
    real_name="销售",
    dept_id=2,
    is_super=False,
    data_scope=2,  # 本部门
)

APPROVAL_TEXT = "第八条 公司采购实行单级审批，由申请部门负责人审批。"
PAYMENT_TEXT = "第十条 应付到期日按收货业务日加供应商账期计算，默认三十天。"
SECRET_TEXT = "内部机密：供应商返点比例为百分之五。"


def _one_hot(index: int) -> list[float]:
    vector = [0.0] * EMBEDDING_DIM
    vector[index] = 1.0
    return vector


class FakeEmbedder:
    """查询向量固定命中第 0 位，所以"审批"那块永远排第一。"""

    name = "fake-embedder"

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [_one_hot(0) for _ in texts]


class FakeReranker:
    """按文本里有没有"审批"打分，用来验证精排会不会盖过向量顺序。"""

    name = "fake-reranker"

    async def score(self, query: str, docs: list[str]) -> list[float]:
        return [0.95 if "审批" in doc else 0.2 for doc in docs]


class LowScoreReranker:
    name = "low"

    async def score(self, query: str, docs: list[str]) -> list[float]:
        return [0.05 for _ in docs]


@pytest.fixture(autouse=True)
async def _clean_kb_tables() -> AsyncIterator[None]:
    async with session_scope() as session:
        await session.execute(text("TRUNCATE kb_chunk, kb_document RESTART IDENTITY CASCADE"))
    yield


async def _seed_documents() -> None:
    async with session_scope() as session:
        policy = KbDocument(
            category="policy", title="采购管理办法", source_name="01.md", chunk_count=1
        )
        finance = KbDocument(
            category="policy", title="库存与应付细则", source_name="02.md", chunk_count=1
        )
        secret = KbDocument(
            category="other",
            title="返点内部件",
            source_name="99.md",
            perm_scope="dept",
            perm_targets=[1],  # 只有部门 1 能看
            chunk_count=1,
        )
        session.add_all([policy, finance, secret])
        await session.flush()
        session.add_all(
            [
                KbChunk(
                    doc_id=policy.id,
                    ordinal=0,
                    section_path="采购管理办法 > 第三章 审批权限",
                    text=APPROVAL_TEXT,
                    embedding=_one_hot(0),
                    embedding_model="fake-embedder",
                ),
                KbChunk(
                    doc_id=finance.id,
                    ordinal=0,
                    section_path="库存与应付细则 > 第四章",
                    text=PAYMENT_TEXT,
                    embedding=_one_hot(1),
                    embedding_model="fake-embedder",
                ),
                KbChunk(
                    doc_id=secret.id,
                    ordinal=0,
                    section_path="内部",
                    text=SECRET_TEXT,
                    embedding=_one_hot(2),
                    embedding_model="fake-embedder",
                ),
            ]
        )
        await session.commit()


def _settings(min_score: float = 0.5) -> Settings:
    return Settings(
        embed_provider="local",
        embed_model="fake-embedder",
        embed_dim=EMBEDDING_DIM,
        rerank_provider="local",
        rerank_model="fake-reranker",
        kb_recall_k=20,
        kb_top_k=5,
        kb_answer_min_score=min_score,
    )


def test_bigrams_and_keyword_score() -> None:
    assert "审批" in bigrams("单级审批")
    assert keyword_score("采购审批", APPROVAL_TEXT) > 0.4
    assert keyword_score("采购审批", "今天天气不错，适合出去走走") == 0.0
    assert keyword_score("", APPROVAL_TEXT) == 0.0


async def test_vector_recall_returns_best_chunk_with_citation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _seed_documents()
    monkeypatch.setattr("app.kb.search.get_embedder", lambda _conf: FakeEmbedder())
    monkeypatch.setattr("app.kb.search.get_reranker", lambda _conf: FakeReranker())

    async with session_scope() as session:
        result = await search(session, ADMIN, "谁能审批采购申请", settings=_settings())

    assert isinstance(result, Answer)
    assert result.rejected is False
    assert result.hits, "应当有命中"
    assert result.hits[0].doc_title == "采购管理办法"
    assert result.answer is not None
    assert "《采购管理办法》" in result.answer
    assert "第三章 审批权限" in result.answer
    # 章节路径不能重复文档标题（"《X》X > 第三章" 这种读起来很蠢）
    assert "采购管理办法 > 第三章" not in result.answer
    assert APPROVAL_TEXT in result.answer


async def test_low_score_is_rejected_without_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    await _seed_documents()
    monkeypatch.setattr("app.kb.search.get_embedder", lambda _conf: FakeEmbedder())
    monkeypatch.setattr("app.kb.search.get_reranker", lambda _conf: LowScoreReranker())

    async with session_scope() as session:
        result = await search(session, ADMIN, "员工年假有几天", settings=_settings(min_score=0.5))

    assert result.rejected is True
    assert result.reason == "low_score"
    assert result.answer is None, "拒答时不能给答案——编一段比不答更糟"
    assert result.hits, "拒答也把候选带回去，方便排查是分数不够还是召回没中"


async def test_keyword_fallback_when_no_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    await _seed_documents()
    monkeypatch.setattr("app.kb.search.get_embedder", lambda _conf: None)
    monkeypatch.setattr("app.kb.search.get_reranker", lambda _conf: None)

    async with session_scope() as session:
        result = await search(session, ADMIN, "采购审批是谁", settings=_settings())

    assert "no_provider" in result.degraded
    assert result.hits, "没有向量也该用关键词召回出结果"
    assert "审批" in result.hits[0].text


async def test_department_scoped_document_is_hidden_from_other_department(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _seed_documents()
    monkeypatch.setattr("app.kb.search.get_embedder", lambda _conf: FakeEmbedder())
    monkeypatch.setattr("app.kb.search.get_reranker", lambda _conf: None)

    async with session_scope() as session:
        admin_view = await search(session, ADMIN, "供应商返点比例", settings=_settings())
    async with session_scope() as session:
        sales_view = await search(session, SALES, "供应商返点比例", settings=_settings())

    admin_titles = {hit.doc_title for hit in admin_view.hits}
    sales_titles = {hit.doc_title for hit in sales_view.hits}

    assert "返点内部件" in admin_titles, "部门 1 的人应当看得到"
    assert "返点内部件" not in sales_titles, "部门 2 的人不该看到别人部门的文档"


async def test_empty_question_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.kb.search.get_embedder", lambda _conf: None)
    monkeypatch.setattr("app.kb.search.get_reranker", lambda _conf: None)
    async with session_scope() as session:
        result = await search(session, ADMIN, "   ", settings=_settings())
    assert result.rejected is True
    assert result.reason == "no_hits"
