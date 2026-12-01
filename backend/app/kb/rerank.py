"""知识库精排：**三档 provider，一个接口**（local / remote / off）。

精排和向量化的分工：
向量化负责"从几万块里捞出 20 块"（召回，宁滥勿缺）；
精排负责"把 20 块排成正确顺序，并给出一个能判拒答的分数"（准）。

**分数的单位由 provider 决定，不要跨 provider 比较**：
- local：`CrossEncoder.predict` 的原样输出（bge-reranker 系列 num_labels=1 时是 logit 或
  sigmoid 后的概率，取决于模型导出方式，探针里会打出来确认）；
- remote：百炼 rerank 的 `relevance_score`（0–1）。

所以拒答阈值必须**按 provider 各标一次**——这正是 garment-ai-ops 踩过的坑：
它把百炼标定的 0.60 套到本地模型上，本地给正确答案只打 0.273，正确回答被当拒答丢掉。
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from functools import lru_cache
from typing import Any, Final, Protocol, runtime_checkable

import httpx

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.kb.errors import ProviderUnavailable

logger = get_logger(__name__)


@runtime_checkable
class RerankProvider(Protocol):
    """精排 provider：给 (query, doc) 打分，**越大越相关**，顺序与入参一致。"""

    name: str

    async def score(self, query: str, docs: list[str]) -> list[float]: ...


class LocalReranker:
    """进程内 `CrossEncoder`。同样懒加载。"""

    kind: Final = "local"

    def __init__(
        self,
        *,
        model: str,
        device: str,
        local_path: str | None = None,
        loader: Callable[[], Any] | None = None,
    ) -> None:
        self.name = model
        self._device = device
        self._target = local_path or model
        self._loader = loader
        self._model: Any = None
        self._lock = threading.Lock()

    def _build(self) -> Any:
        if self._loader is not None:
            return self._loader()
        try:
            from sentence_transformers import CrossEncoder
        except ImportError as exc:  # pragma: no cover - 只在没装 extra 的机器上触发
            raise ProviderUnavailable(
                "本地精排模型不可用：没装 sentence-transformers。"
                "在 backend 下执行 `uv sync --extra embed`（GPU 还要装 CUDA 版 torch）"
            ) from exc
        logger.info("加载本地精排模型", extra={"model": self._target, "device": self._device})
        return CrossEncoder(self._target, device=self._device)

    def _ensure(self) -> Any:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is None:
                self._model = self._build()
        return self._model

    def _predict(self, query: str, docs: list[str]) -> list[float]:
        model = self._ensure()
        pairs = [(query, doc) for doc in docs]
        raw = model.predict(pairs)
        return [float(value) for value in raw]

    async def score(self, query: str, docs: list[str]) -> list[float]:
        if not docs:
            return []
        return await asyncio.to_thread(self._predict, query, list(docs))


class RemoteReranker:
    """远程精排。

    `EAW_RERANK_BASE_URL` 填**完整端点**，不是 base：
    百炼是 `https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank`。
    这里不拼路径，因为 rerank 没有像 `/embeddings` 那样的行业统一后缀，拼错更难查。

    响应形状按百炼文档实现（`output.results[].relevance_score`），解析写得宽容一些，
    也接受 `results` / `data` 和 `score` 字段。**拿到 key 后第一次真调用要复核**。
    """

    kind: Final = "remote"

    def __init__(
        self,
        *,
        model: str,
        base_url: str,
        api_key: str | None = None,
        timeout: float = 20.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not base_url:
            raise ProviderUnavailable(
                "远程精排缺少端点：请设置 EAW_RERANK_BASE_URL（填完整接口地址）"
            )
        self.name = model
        self._url = base_url
        self._api_key = api_key
        self._timeout = timeout
        self._client = client

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    async def _post(self, payload: dict[str, Any]) -> httpx.Response:
        if self._client is not None:
            return await self._client.post(self._url, json=payload, headers=self._headers())
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            return await client.post(self._url, json=payload, headers=self._headers())

    async def score(self, query: str, docs: list[str]) -> list[float]:
        if not docs:
            return []
        payload: dict[str, Any] = {
            "model": self.name,
            "input": {"query": query, "documents": list(docs)},
            # **不发 `return_documents`**：百炼文档里这个参数只对 gte-rerank-v2 / qwen3-rerank /
            # qwen3-vl-rerank 有效，**qwen3.7-text-rerank 不支持**（发了可能直接 400）。
            # 我们只要分数，本来也不需要原文回传。
            "parameters": {"top_n": len(docs)},
        }
        try:
            response = await self._post(payload)
        except httpx.TimeoutException as exc:
            raise ProviderUnavailable(f"精排超时（{self._timeout}s）") from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"精排请求失败：{type(exc).__name__}") from exc

        if response.status_code != 200:
            raise ProviderUnavailable(
                f"精排返回 HTTP {response.status_code}：{response.text[:200]}"
            )

        try:
            body = response.json()
            results = (
                body.get("output", {}).get("results")
                or body.get("results")
                or body.get("data")
                or []
            )
            ordered = sorted(results, key=lambda item: item.get("index", 0))
            if not ordered:
                raise ValueError("results 为空")
            scores = [
                float(item["relevance_score"] if "relevance_score" in item else item["score"])
                for item in ordered
            ]
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise ProviderUnavailable("精排返回体不合法：找不到 results[].relevance_score") from exc

        if len(scores) != len(docs):
            raise ProviderUnavailable(f"精排返回 {len(scores)} 条，请求了 {len(docs)} 条")
        return scores


@lru_cache(maxsize=8)
def _build_reranker(
    kind: str,
    model: str,
    device: str,
    local_path: str | None,
    base_url: str | None,
    api_key: str | None,
    timeout: float,
) -> RerankProvider | None:
    if kind == "off":
        return None
    if kind == "local":
        return LocalReranker(model=model, device=device, local_path=local_path)
    return RemoteReranker(model=model, base_url=base_url or "", api_key=api_key, timeout=timeout)


def model_for(conf: Settings, kind: str | None = None) -> str:
    """这一档实际会用的精排模型名（同 `embedding.model_for` 的理由，D-037）。"""
    effective = conf.rerank_provider if kind is None else kind
    if effective == "remote":
        return conf.rerank_remote_model or conf.rerank_model
    return conf.rerank_model


def get_reranker(settings: Settings | None = None) -> RerankProvider | None:
    """`EAW_RERANK_PROVIDER=off` 时返回 None——检索层据此只做召回、不做重排。"""
    conf = settings or get_settings()
    return _build_reranker(
        conf.rerank_provider,
        model_for(conf),
        conf.rerank_device,
        conf.rerank_local_path,
        conf.rerank_base_url,
        conf.rerank_api_key,
        conf.rerank_timeout_seconds,
    )


def clear_reranker_cache() -> None:
    _build_reranker.cache_clear()
