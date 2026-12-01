"""知识库向量化：**三档 provider，一个接口**（local / remote / off）。

为什么单独一层、不塞进 `ai/gateway.py`：

- 网关管"对话补全"，铁律是永不抛异常、必带降级原因；
- 这里管"向量"，失败时必须让**检索层**知道并自己决定退到关键词检索，所以抛异常。

两条约束写死在这里，别处不要再判断：

1. **输出维度必须等于 `embed_dim`**。`kb_chunk.embedding` 是 `vector(N)`，维度不对的向量
   连插入都会失败；宁可在第一次调用就炸，也不要写进半张表。
2. **只返回已归一化的向量**。余弦距离下归一化与否等价，但归一化省掉每次检索的除法，
   也让"内积 = 余弦"这件事成立（pgvector 的 `<=>` 与 `<#>` 才能互相替代）。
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
from app.kb.errors import DimensionMismatch, ProviderUnavailable

logger = get_logger(__name__)


@runtime_checkable
class EmbeddingProvider(Protocol):
    """向量化 provider。`kind` + `name` 组成指纹写进 `kb_chunk.embedding_model`。"""

    name: str
    dim: int

    @property
    def kind(self) -> str:
        """`local` / `remote`。写成只读属性，好让 `kind: Final = "local"` 也算符合协议。"""
        ...

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """把一批文本转成向量，顺序与入参一致，长度等于 `dim`，已归一化。"""
        ...


def fingerprint_for(kind: str, model: str) -> str:
    """不用造 provider 也能算出指纹（设置页统计"过期向量"时要这个）。"""
    return f"{kind}:{model}"


def provider_fingerprint(embedder: EmbeddingProvider) -> str:
    """指纹形如 `local:bge-m3` / `remote:text-embedding-v3`。

    只记模型名不够：换档之后旧向量会被静默当成同一套（同名不同源还会混检）。
    带上 `kind` 才能既报得出"该重灌"，又不把两个来源的向量放一起比较。
    """
    return fingerprint_for(embedder.kind, embedder.name)


def check_dim(vectors: list[list[float]], dim: int, provider: str) -> list[list[float]]:
    """维度校验。放在这里是因为 local / remote 两条路都必须过这一关。"""
    for vector in vectors:
        if len(vector) != dim:
            raise DimensionMismatch(
                f"{provider} 返回 {len(vector)} 维，配置是 {dim} 维（EAW_EMBED_DIM）。"
                "换向量模型必须同时改这个配置，并对全库重新灌向量。"
            )
    return vectors


class LocalEmbedder:
    """进程内 sentence-transformers。

    **模型懒加载**：只有真的调 `embed()` 才会占显存/内存。这样 `EAW_EMBED_PROVIDER=local`
    但服务只是启动着、没人问问题时，不会白占 1 GB。
    """

    kind: Final = "local"

    def __init__(
        self,
        *,
        model: str,
        dim: int,
        device: str,
        local_path: str | None = None,
        batch_size: int = 16,
        loader: Callable[[], Any] | None = None,
    ) -> None:
        self.name = model
        self.dim = dim
        self._device = device
        self._target = local_path or model
        self._batch_size = batch_size
        self._loader = loader
        self._model: Any = None
        self._lock = threading.Lock()

    def _build(self) -> Any:
        if self._loader is not None:
            return self._loader()
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:  # pragma: no cover - 只在没装 extra 的机器上触发
            raise ProviderUnavailable(
                "本地向量模型不可用：没装 sentence-transformers。"
                "在 backend 下执行 `uv sync --extra embed`（GPU 还要装 CUDA 版 torch）"
            ) from exc
        logger.info("加载本地向量模型", extra={"model": self._target, "device": self._device})
        return SentenceTransformer(self._target, device=self._device)

    def _ensure(self) -> Any:
        if self._model is not None:
            return self._model
        with self._lock:  # 并发首次调用只加载一次
            if self._model is None:
                self._model = self._build()
        return self._model

    def _encode(self, texts: list[str]) -> list[list[float]]:
        model = self._ensure()
        encoded = model.encode(
            texts,
            batch_size=self._batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        vectors = [[float(x) for x in row] for row in encoded]
        return check_dim(vectors, self.dim, self.name)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        # 推理是同步阻塞的，必须挪出事件循环，否则整台服务的请求一起卡住
        return await asyncio.to_thread(self._encode, list(texts))


class RemoteEmbedder:
    """OpenAI 兼容的 `/embeddings`（百炼 compatible-mode、OpenAI、vLLM 都是这个形状）。"""

    kind: Final = "remote"

    def __init__(
        self,
        *,
        model: str,
        dim: int,
        base_url: str,
        api_key: str | None = None,
        timeout: float = 20.0,
        send_dimensions: bool = False,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not base_url:
            raise ProviderUnavailable(
                "远程向量模型缺少端点：请设置 EAW_EMBED_BASE_URL"
                "（百炼是 https://dashscope.aliyuncs.com/compatible-mode/v1）"
            )
        self.name = model
        self.dim = dim
        self._url = base_url.rstrip("/") + "/embeddings"
        self._api_key = api_key
        self._timeout = timeout
        self._send_dimensions = send_dimensions
        self._client = client  # 测试注入；生产为 None，每次请求自建连接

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

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        payload: dict[str, Any] = {"model": self.name, "input": list(texts)}
        if self._send_dimensions:
            payload["dimensions"] = self.dim

        try:
            response = await self._post(payload)
        except httpx.TimeoutException as exc:
            raise ProviderUnavailable(f"向量化超时（{self._timeout}s）") from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"向量化请求失败：{type(exc).__name__}") from exc

        if response.status_code != 200:
            raise ProviderUnavailable(
                f"向量化返回 HTTP {response.status_code}：{response.text[:200]}"
            )
        try:
            items = response.json()["data"]
            ordered = sorted(items, key=lambda item: item.get("index", 0))
            vectors = [[float(x) for x in item["embedding"]] for item in ordered]
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderUnavailable("向量化返回体不合法：缺少 data[].embedding") from exc

        if len(vectors) != len(texts):
            raise ProviderUnavailable(f"向量化返回 {len(vectors)} 条，请求了 {len(texts)} 条")
        return check_dim(vectors, self.dim, self.name)


@lru_cache(maxsize=8)
def _build_embedder(
    kind: str,
    model: str,
    dim: int,
    device: str,
    local_path: str | None,
    base_url: str | None,
    api_key: str | None,
    timeout: float,
    batch_size: int,
    send_dimensions: bool,
) -> EmbeddingProvider | None:
    """按配置造 provider。缓存住是为了让 local 档的模型只加载一次。"""
    if kind == "off":
        return None
    if kind == "local":
        return LocalEmbedder(
            model=model,
            dim=dim,
            device=device,
            local_path=local_path,
            batch_size=batch_size,
        )
    return RemoteEmbedder(
        model=model,
        dim=dim,
        base_url=base_url or "",
        api_key=api_key,
        timeout=timeout,
        send_dimensions=send_dimensions,
    )


def model_for(conf: Settings, kind: str | None = None) -> str:
    """这一档**实际会用**的模型名。

    local 与 remote 是两个不同的模型，名字也必然不同（本地 bge-m3 / 云端 qwen3.7-…），
    所以分两个字段：`embed_model` 给 local，`embed_remote_model` 给 remote（留空则沿用前者）。
    共用一个字段的后果是"切到 local 时页面显示 qwen"，2026-12-02 真踩过（D-037）。
    """
    effective = conf.embed_provider if kind is None else kind
    if effective == "remote":
        return conf.embed_remote_model or conf.embed_model
    return conf.embed_model


def get_embedder(settings: Settings | None = None) -> EmbeddingProvider | None:
    """`EAW_EMBED_PROVIDER=off` 时返回 None——调用方据此走纯关键词检索。"""
    conf = settings or get_settings()
    return _build_embedder(
        conf.embed_provider,
        model_for(conf),
        conf.embed_dim,
        conf.embed_device,
        conf.embed_local_path,
        conf.embed_base_url,
        conf.embed_api_key,
        conf.embed_timeout_seconds,
        conf.embed_batch_size,
        conf.embed_send_dimensions,
    )


def clear_embedder_cache() -> None:
    """测试用：换配置后必须清缓存，否则拿到的是上一个配置的实例。"""
    _build_embedder.cache_clear()
