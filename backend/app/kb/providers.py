"""检索档位的**唯一解析点**：页面设置 → `.env` → 能力检测 → 降级。

为什么要有这一层：期四 4A 当时定的是"不做页面改 provider，真值只在 `.env`"，
期四补丁把它反转了（`plan-changes.md` D-025）。反转之后配置就有**两个来源**，
所以必须有一个地方把"到底谁生效"算清楚，并且把**来源与原因**一起返回给页面——
否则日后没人搞得清"为什么我改了 `.env` 没反应"。

解析顺序（`resolve()`）：

1. `sys_config` 里的页面设置（`kb.embed_provider` / `kb.rerank_provider`）；
   **空字符串 = 不覆盖**，落到 `.env`。
2. 没被页面覆盖就读 `.env`（`EAW_EMBED_PROVIDER` / `EAW_RERANK_PROVIDER`）。
3. **能力检测**（`_probe_*`）：只看"这台机器上有没有这个能力"，**不发任何外部请求**——
   页面一刷新就打一次付费接口是不可接受的。
4. 不可用时按 `kb.provider_fallback` 决定：开 → 退到 remote，关 → 退到 `off`。
   无论哪种，**原因原文带回去**。

两条纪律：

- 本模块**不造 provider 实例**（那是 `embedding.py` / `rerank.py` 的事），只算"该用哪一档"。
  返回的 `Effective.settings` 是原 `Settings` 的副本，已把两个 provider 字段换成生效值——
  调用方照旧 `get_embedder(eff.settings)`，不必知道解析过程。
- 读 `sys_config` 走 `services.settings` 的 60 秒缓存；**改档必须清 provider 缓存**
  （`clear_embedder_cache()` / `clear_reranker_cache()`），否则进程里跑的还是旧实例
  （`AGENTS.md` §5 #24）。
"""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from functools import lru_cache
from typing import Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.kb import embedding as embedding_module
from app.kb import rerank as rerank_module
from app.services import ai_config
from app.services import settings as config_service

# 页面设置的三条业务参数（不是密钥，放 sys_config 名正言顺）
CONFIG_EMBED_PROVIDER: Final = "kb.embed_provider"
CONFIG_RERANK_PROVIDER: Final = "kb.rerank_provider"
CONFIG_FALLBACK: Final = "kb.provider_fallback"

KIND_LOCAL: Final = "local"
KIND_REMOTE: Final = "remote"
KIND_OFF: Final = "off"
KINDS: Final = (KIND_LOCAL, KIND_REMOTE, KIND_OFF)

# 来源：页面设置 / 环境变量 / 不可用后的降级
SOURCE_PAGE: Final = "page"
SOURCE_ENV: Final = "env"
SOURCE_FALLBACK: Final = "fallback"

_TRUE_WORDS: Final = frozenset({"1", "true", "yes", "on"})


@dataclass(frozen=True, slots=True)
class Slot:
    """一档的解析结果。字段与 `GET /settings/runtime` 的回显一一对应。"""

    choice: str
    """页面或 `.env` 明确要的那一档（降级之前）。"""
    page_value: str | None
    """`sys_config` 里的**原始页面值**；`None` 表示页面没设、跟随 `.env`。

    单独留一份是为了让页面能把"我选的是什么"回显准确：只看 `choice` 分不清
    "页面写了 local" 和"没写、.env 是 local"，回显就会自己改自己的值。
    """
    effective: str
    """真正生效的那一档。"""
    source: str
    """生效值的来源：`page` / `env` / `fallback`。"""
    available: bool
    """`choice` 这一档在这台机器上是否可用（能力检测的结论）。"""
    ready_reason: str | None
    """人话：为什么不可用 / 为什么降级。直接显示给用户，不要含糊。"""
    model: str
    """这一档会用的模型名，页面展示用。"""

    @property
    def degraded(self) -> bool:
        """页面要不要标黄：生效值与要的那一档不一致。"""
        return self.effective != self.choice


@dataclass(frozen=True, slots=True)
class Effective:
    """一次解析的完整结果：换好 provider 字段的 Settings + 两档的说明。"""

    settings: Settings
    embed: Slot
    rerank: Slot
    fallback: bool


@lru_cache(maxsize=4)
def _has_module(name: str) -> bool:
    """只看依赖在不在，**不 import**（`import torch` 要几秒，页面每次刷新都付不起）。"""
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):  # 损坏的安装 / 半删的包
        return False


def local_embed_available() -> bool:
    """local 向量档要 sentence-transformers + torch。

    服务器容器里**没装**这套依赖（4D 为省 1.5 GB 镜像与内存砍的），所以恒为 False——
    提示文案必须说准"没装依赖"，不能说"内存不够"。
    """
    return _has_module("sentence_transformers") and _has_module("torch")


def local_rerank_available() -> bool:
    return _has_module("sentence_transformers") and _has_module("torch")


def remote_embed_ready(settings: Settings) -> bool:
    return bool(settings.embed_base_url and settings.embed_api_key)


def remote_rerank_ready(settings: Settings) -> bool:
    return bool(settings.rerank_base_url and settings.rerank_api_key)


def clear_capability_cache() -> None:
    """测试用：模拟"这台机器装没装依赖"。"""
    _has_module.cache_clear()


def _probe_embed(settings: Settings, choice: str) -> tuple[bool, str | None]:
    if choice == KIND_OFF:
        return True, None
    if choice == KIND_LOCAL:
        if local_embed_available():
            return True, None
        return False, "这台机器没装本地向量依赖（sentence-transformers / torch）"
    if remote_embed_ready(settings):
        return True, None
    return False, "远程向量端点或密钥没配全（EAW_EMBED_BASE_URL / EAW_EMBED_API_KEY）"


def _probe_rerank(settings: Settings, choice: str) -> tuple[bool, str | None]:
    if choice == KIND_OFF:
        return True, None
    if choice == KIND_LOCAL:
        if local_rerank_available():
            return True, None
        return False, "这台机器没装本地精排依赖（sentence-transformers / torch）"
    if remote_rerank_ready(settings):
        return True, None
    return False, "远程精排端点或密钥没配全（EAW_RERANK_BASE_URL / EAW_RERANK_API_KEY）"


def _decide(
    *,
    choice: str,
    source: str,
    available: bool,
    reason: str | None,
    fallback: bool,
    alt: str,
    alt_ready: bool,
    alt_reason: str | None,
) -> tuple[str, str, str | None]:
    """把"要哪档 + 可不可用 + 回退开关"算成 `(effective, source, reason)`。

    回退目标固定是 `remote`：`local` 缺依赖时云端是唯一还能出结果的档。
    反过来（`remote` 缺端点）没有回退价值——本机没模型，退 `local` 等于假装能用。
    """
    if available:
        return choice, source, None
    if fallback and choice == KIND_LOCAL:
        if alt_ready:
            return alt, SOURCE_FALLBACK, f"{reason}，已按「自动回退」退到 {alt}"
        return KIND_OFF, SOURCE_FALLBACK, f"{reason}；自动回退也失败（{alt_reason}），已退到 off"
    return KIND_OFF, SOURCE_FALLBACK, f"{reason}，已退到 off（走关键词检索）"


def _normalise_choice(raw: str | None) -> str | None:
    """页面上的值 → 合法档位；空、空白、乱写的都当"没设"（落到 `.env`）。"""
    if raw is None:
        return None
    text = raw.strip().lower()
    if not text:
        return None
    return text if text in KINDS else None


async def resolve(session: AsyncSession, settings: Settings | None = None) -> Effective:
    """算出这次请求到底用哪两档。调用方拿 `Effective.settings` 直接用即可。

    读配置失败（表坏了、行被删了）一律当"没设"处理：**配置表不该让检索起不来**。

    顺序上先套**模型接入**（页面上的 base_url / key / model，D-029），再做能力检测——
    否则"页面填了 key 但没配 .env"会被判成 remote 不可用，用户看到的是一个说自己没配好的页面。
    """
    conf = settings or get_settings()
    conf = ai_config.apply(conf, await ai_config.read_all(session, conf=conf))
    # 精排 key 留空 = 用向量那组的（同一串百炼 key 管两种，D-036）
    conf = ai_config.inherit_rerank_key(conf)

    page_embed = _normalise_choice(await config_service.get_raw(session, CONFIG_EMBED_PROVIDER))
    page_rerank = _normalise_choice(await config_service.get_raw(session, CONFIG_RERANK_PROVIDER))
    fallback = await read_fallback(session)

    choice_embed = page_embed or conf.embed_provider
    source_embed = SOURCE_PAGE if page_embed else SOURCE_ENV
    choice_rerank = page_rerank or conf.rerank_provider
    source_rerank = SOURCE_PAGE if page_rerank else SOURCE_ENV

    embed_ok, embed_reason = _probe_embed(conf, choice_embed)
    rerank_ok, rerank_reason = _probe_rerank(conf, choice_rerank)
    remote_embed_ok, remote_embed_reason = _probe_embed(conf, KIND_REMOTE)
    remote_rerank_ok, remote_rerank_reason = _probe_rerank(conf, KIND_REMOTE)

    eff_embed, src_embed, reason_embed = _decide(
        choice=choice_embed,
        source=source_embed,
        available=embed_ok,
        reason=embed_reason,
        fallback=fallback,
        alt=KIND_REMOTE,
        alt_ready=remote_embed_ok,
        alt_reason=remote_embed_reason,
    )
    eff_rerank, src_rerank, reason_rerank = _decide(
        choice=choice_rerank,
        source=source_rerank,
        available=rerank_ok,
        reason=rerank_reason,
        fallback=fallback,
        alt=KIND_REMOTE,
        alt_ready=remote_rerank_ok,
        alt_reason=remote_rerank_reason,
    )

    return Effective(
        # 只换两个 provider 字段，其余（阈值 / 召回数 / 批次大小）一律保留
        settings=conf.model_copy(
            update={"embed_provider": eff_embed, "rerank_provider": eff_rerank}
        ),
        embed=Slot(
            choice=choice_embed,
            page_value=page_embed,
            effective=eff_embed,
            source=src_embed,
            available=embed_ok,
            ready_reason=reason_embed,
            model=embedding_module.model_for(conf, eff_embed),
        ),
        rerank=Slot(
            choice=choice_rerank,
            page_value=page_rerank,
            effective=eff_rerank,
            source=src_rerank,
            available=rerank_ok,
            ready_reason=reason_rerank,
            model=rerank_module.model_for(conf, eff_rerank),
        ),
        fallback=fallback,
    )


async def read_fallback(session: AsyncSession) -> bool:
    """「本地不可用时自动退云端」开关。**默认开**：能出结果比悄悄降级好，且原因会显示。"""
    raw = await config_service.get_raw(session, CONFIG_FALLBACK)
    if raw is None:
        return True
    return raw.strip().lower() in _TRUE_WORDS
