"""知识库问答历史（4C-1）。

守三件事：
1. 问过就留痕，**拒答也留**（"问过但没答案"正是要复盘的那类问题）；
2. 只看自己的：别人问你也不知道问过；
3. `hits` 里不存原文（原文按 `chunk_id` 回查 `kb_chunk`）。
"""

from __future__ import annotations

import pytest
from app.core.db import session_scope
from app.models.kb import KbChatHistory
from httpx import AsyncClient
from sqlalchemy import select
from tests.conftest import csrf_token, login

AUTH = "X-CSRF-Token"


@pytest.fixture
def fake_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    """向量与精排换成假的：历史用例不验证检索质量，只要"问过就有记录"。

    不从 `test_kb_api` import（那个 fixture 名字一旦被当参数写，ruff 会报 F811
    重复定义）——两处各留一份，故意重复的 15 行。
    """

    class _Embedder:
        kind = "local"
        name = "fake-embedder"

        async def embed(self, texts: list[str]) -> list[list[float]]:
            return [[0.1, 0.2] + [0.0] * 1022 for _ in texts]

    class _Reranker:
        name = "fake-reranker"

        async def score(self, query: str, docs: list[str]) -> list[float]:
            return [0.9 if "审批" in doc else 0.1 for doc in docs]

    monkeypatch.setattr("app.services.kb.get_embedder", lambda _conf: _Embedder())
    monkeypatch.setattr("app.kb.search.get_embedder", lambda _conf: _Embedder())
    monkeypatch.setattr("app.kb.search.get_reranker", lambda _conf: _Reranker())


async def _history(client: AsyncClient) -> dict:
    resp = await client.get("/api/v1/kb/history")
    assert resp.status_code == 200, resp.text
    data: dict = resp.json()["data"]
    return data


async def test_ask_records_history(client: AsyncClient, seeded: None, fake_providers: None) -> None:
    """没上传任何文档时 /ask 会拒答——**拒答也要记一条**。"""
    await login(client, "admin")
    ask = await client.post(
        "/api/v1/kb/ask",
        json={"question": "谁能审批"},
        headers={AUTH: csrf_token(client)},
    )
    assert ask.status_code == 200, ask.text
    assert ask.json()["data"]["rejected"] is True

    data = await _history(client)
    assert data["total"] == 1
    row = data["items"][0]
    assert row["question"] == "谁能审批"
    assert row["rejected"] is True
    assert row["reason"] in {"no_hits", "low_score"}
    assert row["answer"] is None
    assert row["hit_count"] == 0
    assert row["threshold"] is not None


async def test_history_is_per_user(
    client: AsyncClient, second_client: AsyncClient, seeded: None, fake_providers: None
) -> None:
    await login(client, "admin")
    await client.post(
        "/api/v1/kb/ask", json={"question": "年假几天"}, headers={AUTH: csrf_token(client)}
    )
    assert (await _history(client))["total"] == 1

    # 换个人登录：他自己的历史是空的，也看不到 admin 那条
    await login(second_client, "buyer01")
    assert (await _history(second_client))["total"] == 0
    await second_client.post(
        "/api/v1/kb/ask",
        json={"question": "库存怎么查"},
        headers={AUTH: csrf_token(second_client)},
    )
    assert (await _history(second_client))["total"] == 1
    # admin 那边还是只有他自己问的那条
    assert (await _history(client))["total"] == 1


async def test_history_requires_kb_ask_menu(client: AsyncClient, seeded: None) -> None:
    """`sales01` 没有 `kb:ask`：历史也看不到（没问过就不该有入口）。"""
    await login(client, "sales01")
    assert (await client.get("/api/v1/kb/history")).status_code == 403


async def test_history_rows_keep_no_document_text(
    client: AsyncClient, seeded: None, fake_providers: None
) -> None:
    """`hits` 只留定位信息，不留原文——同一段话不该在两处存。"""
    await login(client, "admin")
    await client.post(
        "/api/v1/kb/ask", json={"question": "谁能审批"}, headers={AUTH: csrf_token(client)}
    )
    async with session_scope() as session:
        rows = list((await session.execute(select(KbChatHistory))).scalars().all())
    assert len(rows) == 1
    for hit in rows[0].hits:
        assert set(hit) == {"chunk_id", "doc_id", "title", "section_path", "score"}
