"""知识库 provider 的单元测试：**不需要数据库、不需要真模型、不需要网络**。

local 档用注入的假模型验证编排逻辑（加载一次、维度校验、异常透传）；
remote 档用 `httpx.MockTransport` 验证请求形状、乱序返回的重新排序、错误映射。
"""

from __future__ import annotations

import sys
from collections.abc import Callable

import httpx
import pytest
from app.core.config import Settings
from app.kb.embedding import (
    LocalEmbedder,
    RemoteEmbedder,
    clear_embedder_cache,
    get_embedder,
)
from app.kb.errors import DimensionMismatch, ProviderUnavailable
from app.kb.rerank import (
    LocalReranker,
    RemoteReranker,
    clear_reranker_cache,
    get_reranker,
)


class FakeEncoder:
    """假 sentence-transformers 模型：记录调用次数，返回固定维度向量。"""

    def __init__(self, dim: int = 4) -> None:
        self.dim = dim
        self.calls: list[list[str]] = []

    def encode(self, texts: list[str], **_: object) -> list[list[float]]:
        self.calls.append(list(texts))
        return [[0.1 * (i + 1)] * self.dim for i, _ in enumerate(texts)]


class FakeCrossEncoder:
    def __init__(self, scores: list[float] | None = None) -> None:
        self.scores = scores if scores is not None else [0.9, 0.1]
        self.calls: list[list[tuple[str, str]]] = []

    def predict(self, pairs: list[tuple[str, str]]) -> list[float]:
        self.calls.append(list(pairs))
        return self.scores[: len(pairs)]


@pytest.fixture(autouse=True)
def _clear_caches() -> None:
    """每个用例前后都清 provider 缓存，否则上一个用例的配置会漏到下一个。"""
    clear_embedder_cache()
    clear_reranker_cache()
    yield
    clear_embedder_cache()
    clear_reranker_cache()


def _settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "embed_provider": "off",
        "rerank_provider": "off",
        "embed_dim": 64,  # 配置层要求 >= 64；单测里直接构造 provider 时才用更小的假维度
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


# ---------------------------------------------------------------- 向量化：工厂


def test_embedder_off_returns_none() -> None:
    assert get_embedder(_settings(embed_provider="off")) is None


def test_embedder_local_builds_local_provider() -> None:
    provider = get_embedder(_settings(embed_provider="local", embed_model="fake-model"))
    assert isinstance(provider, LocalEmbedder)
    assert provider.name == "fake-model"
    assert provider.dim == 64


def test_embedder_remote_without_base_url_raises() -> None:
    with pytest.raises(ProviderUnavailable, match="EAW_EMBED_BASE_URL"):
        get_embedder(_settings(embed_provider="remote", embed_base_url=None))


# ---------------------------------------------------------------- 向量化：local


async def test_local_embedder_loads_once_and_checks_dim() -> None:
    encoder = FakeEncoder(dim=4)
    loads: list[int] = []

    def loader() -> FakeEncoder:
        loads.append(1)
        return encoder

    embedder = LocalEmbedder(model="fake", dim=4, device="cpu", loader=loader)
    first = await embedder.embed(["甲", "乙"])
    second = await embedder.embed(["丙"])

    assert len(first) == 2 and all(len(vec) == 4 for vec in first)
    assert len(second) == 1
    assert len(loads) == 1, "模型只能加载一次"
    assert encoder.calls == [["甲", "乙"], ["丙"]]


async def test_local_embedder_empty_input_skips_model() -> None:
    def loader() -> FakeEncoder:
        raise AssertionError("空输入不该触发模型加载")

    embedder = LocalEmbedder(model="fake", dim=4, device="cpu", loader=loader)
    assert await embedder.embed([]) == []


async def test_local_embedder_dimension_mismatch() -> None:
    embedder = LocalEmbedder(model="fake", dim=4, device="cpu", loader=lambda: FakeEncoder(dim=3))
    with pytest.raises(DimensionMismatch, match="配置是 4 维"):
        await embedder.embed(["甲"])


async def test_local_embedder_without_dependency_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    # sys.modules 里塞 None，`import sentence_transformers` 会抛 ImportError
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    embedder = LocalEmbedder(model="fake", dim=4, device="cpu")
    with pytest.raises(ProviderUnavailable, match="uv sync --extra embed"):
        await embedder.embed(["甲"])


# ---------------------------------------------------------------- 向量化：remote


def _client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_remote_embedder_sorts_by_index() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": [0.2, 0.2, 0.2, 0.2]},
                    {"index": 0, "embedding": [0.1, 0.1, 0.1, 0.1]},
                ]
            },
        )

    async with _client(handler) as client:
        embedder = RemoteEmbedder(
            model="text-embedding-v3",
            dim=4,
            base_url="https://example.test/compatible-mode/v1/",
            api_key="sk-test",
            client=client,
        )
        vectors = await embedder.embed(["甲", "乙"])

    assert vectors == [[0.1] * 4, [0.2] * 4], "必须按 index 重排，不能信返回顺序"
    assert seen["url"] == "https://example.test/compatible-mode/v1/embeddings"
    assert seen["auth"] == "Bearer sk-test"


async def test_remote_embedder_sends_dimensions_only_when_asked() -> None:
    bodies: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.0] * 4}]})

    async with _client(handler) as client:
        plain = RemoteEmbedder(model="m", dim=4, base_url="https://x.test/v1", client=client)
        await plain.embed(["甲"])
        explicit = RemoteEmbedder(
            model="m", dim=4, base_url="https://x.test/v1", client=client, send_dimensions=True
        )
        await explicit.embed(["甲"])

    assert "dimensions" not in bodies[0]
    assert bodies[1]["dimensions"] == 4


async def test_remote_embedder_http_error() -> None:
    async with _client(lambda _: httpx.Response(401, text="bad key")) as client:
        embedder = RemoteEmbedder(model="m", dim=4, base_url="https://x.test/v1", client=client)
        with pytest.raises(ProviderUnavailable, match="HTTP 401"):
            await embedder.embed(["甲"])


async def test_remote_embedder_timeout() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("boom")

    async with _client(handler) as client:
        embedder = RemoteEmbedder(model="m", dim=4, base_url="https://x.test/v1", client=client)
        with pytest.raises(ProviderUnavailable, match="超时"):
            await embedder.embed(["甲"])


async def test_remote_embedder_bad_body() -> None:
    async with _client(lambda _: httpx.Response(200, json={"nope": 1})) as client:
        embedder = RemoteEmbedder(model="m", dim=4, base_url="https://x.test/v1", client=client)
        with pytest.raises(ProviderUnavailable, match="返回体不合法"):
            await embedder.embed(["甲"])


async def test_remote_embedder_count_mismatch() -> None:
    body = {"data": [{"index": 0, "embedding": [0.0] * 4}]}
    async with _client(lambda _: httpx.Response(200, json=body)) as client:
        embedder = RemoteEmbedder(model="m", dim=4, base_url="https://x.test/v1", client=client)
        with pytest.raises(ProviderUnavailable, match="返回 1 条，请求了 2 条"):
            await embedder.embed(["甲", "乙"])


# ---------------------------------------------------------------- 精排


def test_reranker_off_returns_none() -> None:
    assert get_reranker(_settings(rerank_provider="off")) is None


def test_reranker_local_builds_local_provider() -> None:
    provider = get_reranker(_settings(rerank_provider="local", rerank_model="fake-rr"))
    assert isinstance(provider, LocalReranker)
    assert provider.name == "fake-rr"


async def test_local_reranker_scores_in_order() -> None:
    model = FakeCrossEncoder(scores=[0.9, 0.4, 0.1])
    reranker = LocalReranker(model="fake", device="cpu", loader=lambda: model)
    scores = await reranker.score("问题", ["甲", "乙", "丙"])

    assert scores == [0.9, 0.4, 0.1]
    assert model.calls[0] == [("问题", "甲"), ("问题", "乙"), ("问题", "丙")]


async def test_local_reranker_empty_docs() -> None:
    def loader() -> FakeCrossEncoder:
        raise AssertionError("空候选不该触发模型加载")

    reranker = LocalReranker(model="fake", device="cpu", loader=loader)
    assert await reranker.score("问题", []) == []


async def test_remote_reranker_parses_unordered_results() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "output": {
                    "results": [
                        {"index": 2, "relevance_score": 0.11},
                        {"index": 0, "relevance_score": 0.93},
                        {"index": 1, "relevance_score": 0.55},
                    ]
                }
            },
        )

    async with _client(handler) as client:
        reranker = RemoteReranker(
            model="gte-rerank-v2", base_url="https://x.test/rerank", client=client
        )
        scores = await reranker.score("谁审批", ["甲", "乙", "丙"])

    assert scores == [0.93, 0.55, 0.11]
    body = seen["body"]
    assert isinstance(body, dict)
    assert body["input"] == {"query": "谁审批", "documents": ["甲", "乙", "丙"]}
    # qwen3.7-text-rerank 不支持 return_documents，发了可能 400 → 只发 top_n
    assert body["parameters"] == {"top_n": 3}


async def test_remote_reranker_requires_endpoint() -> None:
    with pytest.raises(ProviderUnavailable, match="EAW_RERANK_BASE_URL"):
        RemoteReranker(model="gte-rerank-v2", base_url="")


async def test_remote_reranker_bad_body() -> None:
    async with _client(lambda _: httpx.Response(200, json={"output": {}})) as client:
        reranker = RemoteReranker(model="m", base_url="https://x.test/rerank", client=client)
        with pytest.raises(ProviderUnavailable, match="不合法"):
            await reranker.score("问题", ["甲"])
