"""知识库接口的端到端测试：上传 → 列表 → 详情 → 问答 → 权限。"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from app.core.db import session_scope
from app.core.ids import join_list
from app.core.menus import Menu
from app.core.security import hash_password
from app.models.org import Role, User
from app.seed import DEMO_PASSWORD
from httpx import AsyncClient
from sqlalchemy import text
from tests.conftest import csrf_token, login

pytestmark = pytest.mark.db

SAMPLE = """# 采购管理办法

## 第三章 审批权限

第八条 公司采购实行单级审批，由申请部门负责人审批，不设金额分级。

第九条 驳回必须填写意见，意见永久保存。
""".encode()


@pytest.fixture(autouse=True)
async def _clean_kb_tables() -> AsyncIterator[None]:
    async with session_scope() as session:
        await session.execute(text("TRUNCATE kb_chunk, kb_document RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def fake_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    """向量和精排都换成假的：接口测试不验证模型质量。"""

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


async def _upload(client: AsyncClient, *, title: str = "采购管理办法") -> dict:
    files = {"file": ("01-purchase-policy.md", SAMPLE, "text/markdown")}
    data = {"title": title, "category": "policy", "perm_scope": "all"}
    response = await client.post(
        "/api/v1/kb/documents", files=files, data=data, headers={"X-CSRF-Token": csrf_token(client)}
    )
    assert response.status_code == 200, response.text
    # 上传返回 {document, created_new_version}
    return response.json()["data"]["document"]


async def test_upload_list_and_detail(
    client: AsyncClient, seeded: None, fake_providers: None
) -> None:
    await login(client, "admin")
    created = await _upload(client)

    assert created["title"] == "采购管理办法"
    assert created["category_label"] == "制度"
    assert created["chunk_count"] >= 1
    assert created["vector_status"] == 1, "有假 provider 时应当直接向量化成功"

    listed = (await client.get("/api/v1/kb/documents")).json()["data"]
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == created["id"]

    detail = (await client.get(f"/api/v1/kb/documents/{created['id']}")).json()["data"]
    assert detail["chunks"], "详情要带切片，前端引用抽屉靠它"
    assert detail["chunks"][0]["embedded"] is True
    assert "第三章" in detail["chunks"][0]["section_path"]


async def test_ask_returns_answer_with_citation(
    client: AsyncClient, seeded: None, fake_providers: None
) -> None:
    await login(client, "admin")
    await _upload(client)

    response = await client.post(
        "/api/v1/kb/ask",
        json={"question": "采购申请由谁审批"},
        headers={"X-CSRF-Token": csrf_token(client)},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]

    assert data["rejected"] is False
    assert "《采购管理办法》" in data["answer"]
    assert data["hits"][0]["section_path"]
    assert data["threshold"] == 0.5


async def test_ask_rejects_when_nothing_uploaded(
    client: AsyncClient, seeded: None, fake_providers: None
) -> None:
    await login(client, "admin")
    response = await client.post(
        "/api/v1/kb/ask",
        json={"question": "员工年假有几天"},
        headers={"X-CSRF-Token": csrf_token(client)},
    )
    data = response.json()["data"]
    assert data["rejected"] is True
    assert data["answer"] is None
    assert data["reason"] in {"no_hits", "low_score"}


async def test_upload_rejects_unsupported_type(
    client: AsyncClient, seeded: None, fake_providers: None
) -> None:
    await login(client, "admin")
    files = {"file": ("virus.exe", b"binary", "application/octet-stream")}
    response = await client.post(
        "/api/v1/kb/documents",
        files=files,
        data={"title": "x", "category": "other"},
        headers={"X-CSRF-Token": csrf_token(client)},
    )
    assert response.status_code in {400, 422}


async def test_user_without_menu_is_forbidden(client: AsyncClient, seeded: None) -> None:
    """自己造一个只有 `workbench:todo` 的账号来验 403。

    不拿种子账号当反例：种子菜单一改，这条断言就变成假绿或假红——加 CRM 时踩过
    （给销售多加了 `kb:ask`，这条从 403 变 200）。
    """
    async with session_scope() as session:
        role = Role(
            code="no-kb",
            name="无知识库权限",
            menu_codes=join_list([Menu.TODO]),
            data_scope=1,
        )
        session.add(role)
        await session.flush()
        session.add(
            User(
                username="nokb01",
                real_name="无知识库权限",
                dept_id=1,
                password_hash=hash_password(DEMO_PASSWORD),
                role_ids=join_list([role.id]),
            )
        )

    await login(client, "nokb01")
    ask = await client.post(
        "/api/v1/kb/ask",
        json={"question": "谁能审批"},
        headers={"X-CSRF-Token": csrf_token(client)},
    )
    assert ask.status_code == 403

    listing = await client.get("/api/v1/kb/documents")
    assert listing.status_code == 403
