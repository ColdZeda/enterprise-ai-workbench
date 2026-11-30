"""检索与拒答的测试：召回顺序、阈值拒答、关键词降级、文档可见范围、provider 组合。

用真实 PostgreSQL（pgvector 的余弦距离排序没法用 mock 验证），
向量和精排都用假 provider——**测的是编排逻辑，不是模型质量**（模型质量由探针测）。

`test_provider_matrix` 把 `local / remote / off` 两维的 9 种组合全跑一遍，锁住"哪一格用哪套判据"。
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from app.core.config import Settings
from app.core.db import session_scope
from app.core.principal import Principal
from app.kb.errors import ProviderUnavailable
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

QUESTION = "谁能审批采购申请"


def _one_hot(index: int) -> list[float]:
    vector = [0.0] * EMBEDDING_DIM
    vector[index] = 1.0
    return vector


class FakeEmbedder:
    """查询向量固定命中第 0 位，所以"审批"那块永远排第一。"""

    kind = "local"
    name = "fake-embedder"
    dim = EMBEDDING_DIM

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [_one_hot(0) for _ in texts]


class FakeRemoteEmbedder(FakeEmbedder):
    """同一个假模型，只是挂 remote 档——指纹不一样，用来验指纹隔离。"""

    kind = "remote"


class FakeReranker:
    """按文本里有没有"审批"打分，用来验证精排会不会盖过向量顺序。"""

    name = "fake-reranker"

    async def score(self, query: str, docs: list[str]) -> list[float]:
        return [0.95 if "审批" in doc else 0.2 for doc in docs]


class LowScoreReranker:
    name = "low"

    async def score(self, query: str, docs: list[str]) -> list[float]:
        return [0.05 for _ in docs]


class BrokenEmbedder(FakeEmbedder):
    async def embed(self, texts: list[str]) -> list[list[float]]:
        raise ProviderUnavailable("向量化超时（20s）")


class BrokenReranker:
    name = "broken"

    async def score(self, query: str, docs: list[str]) -> list[float]:
        raise ProviderUnavailable("精排超时（20s）")


@pytest.fixture(autouse=True)
async def _clean_kb_tables() -> AsyncIterator[None]:
    async with session_scope() as session:
        await session.execute(text("TRUNCATE kb_chunk, kb_document RESTART IDENTITY CASCADE"))
    yield


async def _seed_documents(embedding_model: str = "local:fake-embedder") -> None:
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
                    embedding_model=embedding_model,
                ),
                KbChunk(
                    doc_id=finance.id,
                    ordinal=0,
                    section_path="库存与应付细则 > 第四章",
                    text=PAYMENT_TEXT,
                    embedding=_one_hot(1),
                    embedding_model=embedding_model,
                ),
                KbChunk(
                    doc_id=secret.id,
                    ordinal=0,
                    section_path="内部",
                    text=SECRET_TEXT,
                    embedding=_one_hot(2),
                    embedding_model=embedding_model,
                ),
            ]
        )
        await session.commit()


def _settings(*, embed: str = "local", rerank: str = "local", min_score: float = 0.5) -> Settings:
    return Settings(
        embed_provider=embed,
        embed_model="fake-embedder",
        embed_dim=EMBEDDING_DIM,
        rerank_provider=rerank,
        rerank_model="fake-reranker",
        kb_recall_k=20,
        kb_top_k=5,
        kb_answer_min_score=min_score,
    )


def _use(
    monkeypatch: pytest.MonkeyPatch,
    *,
    embedder: object | None,
    reranker: object | None,
) -> None:
    monkeypatch.setattr("app.kb.search.get_embedder", lambda _conf: embedder)
    monkeypatch.setattr("app.kb.search.get_reranker", lambda _conf: reranker)


def test_bigrams_and_keyword_score() -> None:
    assert "审批" in bigrams("单级审批")
    assert keyword_score("采购审批", APPROVAL_TEXT) > 0.4
    assert keyword_score("采购审批", "今天天气不错，适合出去走走") == 0.0
    assert keyword_score("", APPROVAL_TEXT) == 0.0


async def test_vector_recall_returns_best_chunk_with_citation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _seed_documents()
    _use(monkeypatch, embedder=FakeEmbedder(), reranker=FakeReranker())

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
    _use(monkeypatch, embedder=FakeEmbedder(), reranker=LowScoreReranker())

    async with session_scope() as session:
        result = await search(session, ADMIN, "员工年假有几天", settings=_settings(min_score=0.5))

    assert result.rejected is True
    assert result.reason == "low_score"
    assert result.answer is None, "拒答时不能给答案——编一段比不答更糟"
    assert result.hits, "拒答也把候选带回去，方便排查是分数不够还是召回没中"


async def test_keyword_fallback_when_no_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    await _seed_documents()
    _use(monkeypatch, embedder=None, reranker=None)

    async with session_scope() as session:
        result = await search(
            session, ADMIN, QUESTION, settings=_settings(embed="off", rerank="off")
        )

    assert "no_provider" in result.degraded
    assert result.hits, "没有向量也该用关键词召回出结果"
    assert "审批" in result.hits[0].text
    # 没有精排就判不了拒答，只给候选（D-012.5）
    assert result.rejected is True
    assert result.reason == "no_reranker"


async def test_department_scoped_document_is_hidden_from_other_department(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _seed_documents()
    # 关掉精排：这一条只验可见范围，开精排会把 0.2 的候选当"没过线"滤掉
    _use(monkeypatch, embedder=FakeEmbedder(), reranker=None)

    async with session_scope() as session:
        admin_view = await search(
            session, ADMIN, "供应商返点比例", settings=_settings(rerank="off")
        )
    async with session_scope() as session:
        sales_view = await search(
            session, SALES, "供应商返点比例", settings=_settings(rerank="off")
        )

    admin_titles = {hit.doc_title for hit in admin_view.hits}
    sales_titles = {hit.doc_title for hit in sales_view.hits}

    assert "返点内部件" in admin_titles, "部门 1 的人应当看得到"
    assert "返点内部件" not in sales_titles, "部门 2 的人不该看到别人部门的文档"


async def test_empty_question_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch, embedder=None, reranker=None)
    async with session_scope() as session:
        result = await search(session, ADMIN, "   ", settings=_settings(embed="off", rerank="off"))
    assert result.rejected is True
    assert result.reason == "no_hits"


# ---- 9 格矩阵：embed × rerank 各自三档，锁住每一格的判据 ----


def _embedder_for(kind: str) -> FakeEmbedder | None:
    if kind == "off":
        return None
    return FakeEmbedder() if kind == "local" else FakeRemoteEmbedder()


@pytest.mark.parametrize("embed_kind", ["local", "remote", "off"])
@pytest.mark.parametrize("rerank_kind", ["local", "remote", "off"])
async def test_provider_matrix(
    monkeypatch: pytest.MonkeyPatch, embed_kind: str, rerank_kind: str
) -> None:
    # 用哪档向量，块就得记哪档的指纹；off 档不看指纹
    fingerprint = "local:fake-embedder" if embed_kind == "off" else f"{embed_kind}:fake-embedder"
    await _seed_documents(embedding_model=fingerprint)
    _use(
        monkeypatch,
        embedder=_embedder_for(embed_kind),
        reranker=None if rerank_kind == "off" else FakeReranker(),
    )

    async with session_scope() as session:
        result = await search(
            session,
            ADMIN,
            QUESTION,
            settings=_settings(embed=embed_kind, rerank=rerank_kind),
        )

    assert result.hits, f"{embed_kind}+{rerank_kind}：总该召回得到东西"
    if rerank_kind == "off":
        # 没有精排分就不判拒答，但候选要带回来
        assert result.rejected is True
        assert result.reason == "no_reranker"
        assert result.answer is None
    else:
        assert result.rejected is False, f"{embed_kind}+{rerank_kind}：精排给了 0.95，不该拒"
        assert result.hits[0].doc_title == "采购管理办法"
        assert result.answer is not None

    if embed_kind == "off":
        assert "no_provider" in result.degraded
    else:
        assert "provider_mismatch" not in result.degraded


# ---- 两条降级路径 + 指纹不匹配 ----


async def test_vector_failure_falls_back_to_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    await _seed_documents()
    _use(monkeypatch, embedder=BrokenEmbedder(), reranker=FakeReranker())

    async with session_scope() as session:
        result = await search(session, ADMIN, QUESTION, settings=_settings())

    assert "vector_failed" in result.degraded
    assert "审批" in result.hits[0].text, "向量挂了也要靠关键词捞到"
    assert result.rejected is False, "精排还在，就该照常判"


async def test_rerank_failure_rejects_instead_of_answering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _seed_documents()
    _use(monkeypatch, embedder=FakeEmbedder(), reranker=BrokenReranker())

    async with session_scope() as session:
        result = await search(session, ADMIN, QUESTION, settings=_settings())

    assert result.rejected is True, "精排挂了不能拿余弦分冒充相关度"
    assert result.reason == "rerank_unavailable"
    assert result.answer is None
    assert result.hits, "候选仍要带回去，方便排查"
    assert "rerank_failed" in result.degraded


async def test_provider_mismatch_is_reported_not_silently_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 库里是 remote 算的，现在配的是 local：不该报"没有相关内容"
    await _seed_documents(embedding_model="remote:other-model")
    _use(monkeypatch, embedder=FakeEmbedder(), reranker=FakeReranker())

    async with session_scope() as session:
        result = await search(session, ADMIN, QUESTION, settings=_settings())

    assert result.rejected is True
    assert result.reason == "provider_mismatch"
    assert "provider_mismatch" in result.degraded
    assert result.hits == (), "旧向量不参与检索，也不能当成命中"
