"""模型接入配置：三组（对话 / 向量 / 精排）各一份 `base_url` + `api_key` + `model`。

期四补丁 D（`plan-changes.md` D-029）把"密钥只放 `.env`"反转过来了，理由只有一个：
**用户要自己在页面上填 key**，改 `.env` 再重启容器对一个演示项目太重。

反转之后必须守住四条：

1. **`api_key` 加密存库**（`is_secret=true`），明文只在进程内短暂存在；
2. **write-only**：接口只回显 `sk-****abcd` 与"已配置/未配置"，**永不回传明文**；
   留空提交 = 保持原值（否则改个 model 就会把 key 清掉）；
3. **审计不记值**：`sys_oper_log.detail` 只写"更新了向量密钥（sk-****abcd）"；
4. **优先级**：页面值覆盖 `.env`，与检索档位同一套规则（`kb/providers.py` 先套这一层）。

`EAW_SECRET_KEY` 换了之后旧密文解不开（`undecryptable=True`），页面必须显示"需要重新填写"。

**回显也要走这条优先级**（D-039）：`read_group()` 只读库里的页面值，`.env` 那份从它这里出不来，
所以只靠它做回显会出现"`.env` 明明配好、页面写着未就绪"的自相矛盾——同屏上方档位卡还写着
"云端生效"、向量统计还挂着 `remote:qwen3.7-...`。表格对外一律用 `read_views()`（页面 + `.env`
兜底后的**生效视图**），`read_group()` 只当内部零件用。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Final

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import decrypt, encrypt, mask
from app.core.errors import BadRequestError
from app.core.logging import get_logger
from app.core.net_guard import check_url
from app.models.system import GROUP_AI, VALUE_STR
from app.services import settings as config_service

logger = get_logger(__name__)

KINDS: Final = ("llm", "embed", "rerank")
KIND_LABELS: Final[dict[str, str]] = {
    "llm": "对话模型",
    "embed": "向量模型",
    "rerank": "精排模型",
}
FIELDS: Final = ("base_url", "api_key", "model")
FIELD_LABELS: Final[dict[str, str]] = {
    "base_url": "端点",
    "api_key": "密钥",
    "model": "模型名",
}

# 连通性测试的超时。**5 秒**：这是给人点按钮用的，等太久等于卡死（D-029 第二条限制）。
PROBE_TIMEOUT_SECONDS: Final = 5.0

# 这一行的值从哪来（D-039）。给页面标 tag 用，不参与任何判断。
SOURCE_PAGE: Final = "page"
SOURCE_ENV: Final = "env"
SOURCE_MIXED: Final = "page+env"
SOURCE_NONE: Final = "none"

# 生效的那串密钥从哪来。`_embed_*` 两种是精排沿用向量那组的 key（D-036）：
# 页面上填过向量 key → `embed_page`；页面没填但 `.env` 有 → `embed_env`。
KEY_FROM_PAGE: Final = "page"
KEY_FROM_EMBED_PAGE: Final = "embed_page"
KEY_FROM_ENV: Final = "env"
KEY_FROM_EMBED_ENV: Final = "embed_env"
KEY_FROM_NONE: Final = "none"


def config_key(kind: str, field: str) -> str:
    """`ai.embed_api_key` 这种。带 `ai.` 前缀，通用参数表按 `group_code` 分组时不靠人工维护。"""
    return f"ai.{kind}_{field}"


@dataclass(frozen=True, slots=True)
class GroupConfig:
    """一组的当前值。`api_key` 是**解密后的明文**，只在进程内用，出接口前一定要 `mask()`。"""

    base_url: str | None
    api_key: str | None
    model: str | None
    # 库里有没有这一行（有值但解不开时 also True）
    api_key_set: bool
    api_key_masked: str | None
    # 有密文但解不开 = 换了 EAW_SECRET_KEY，页面要提示重新填写
    undecryptable: bool

    @property
    def ready(self) -> bool:
        """**只看页面这一组填全了没有**。对外回显请用 `GroupView.ready`（含 `.env` 兜底）。"""
        return bool(self.base_url and self.api_key and self.model)


async def read_group(
    session: AsyncSession, kind: str, *, conf: Settings | None = None
) -> GroupConfig:
    settings = conf or get_settings()
    raw = {
        field: await config_service.get_raw(session, config_key(kind, field)) for field in FIELDS
    }
    token = (raw["api_key"] or "").strip()
    plain = decrypt(token, secret_key=settings.secret_key) if token else None
    return GroupConfig(
        base_url=(raw["base_url"] or "").strip() or None,
        api_key=plain,
        model=(raw["model"] or "").strip() or None,
        api_key_set=bool(token),
        api_key_masked=mask(plain),
        undecryptable=bool(token) and plain is None,
    )


async def read_all(
    session: AsyncSession, *, conf: Settings | None = None
) -> dict[str, GroupConfig]:
    settings = conf or get_settings()
    return {kind: await read_group(session, kind, conf=settings) for kind in KINDS}


def _env_facts(conf: Settings, kind: str) -> tuple[str | None, str | None, str | None]:
    """纯 `.env` 一侧的（端点, 云端模型名, 密钥）。**不含页面值、不做任何继承。**

    模型名取 `{kind}_remote_model or {kind}_model`：这张表的列是"模型名（云端）"，
    而 D-037 之后本地与云端各有一个名字，读错那个会显示成本地模型（切到 local 时被抓过现行）。
    """
    if kind == "llm":
        return (conf.llm_base_url or None, conf.llm_model or None, conf.llm_api_key or None)
    if kind == "embed":
        return (
            conf.embed_base_url or None,
            conf.embed_remote_model or conf.embed_model or None,
            conf.embed_api_key or None,
        )
    return (
        conf.rerank_base_url or None,
        conf.rerank_remote_model or conf.rerank_model or None,
        conf.rerank_api_key or None,
    )


@dataclass(frozen=True, slots=True)
class GroupView:
    """「模型接入」表格的一行：**页面值 + `.env` 兜底**后的生效视图（D-039）。

    `page` 是页面自己填了什么（输入框回显这个，没填就是空框）；
    `env_*` 是 `.env` 有什么（输入框空着时显示成"跟随 .env：xxx"）；
    `base_url` / `model` / `key_from` 是**真正在跑的那份**，`ready` 按它算。
    """

    page: GroupConfig
    env_base_url: str | None
    env_model: str | None
    env_key_set: bool
    base_url: str | None
    model: str | None
    key_from: str
    source: str
    ready: bool


async def read_views(
    session: AsyncSession, *, conf: Settings | None = None
) -> dict[str, GroupView]:
    """三组的生效视图。优先级与 `apply()` 完全相同，只是**把两个来源都留下来**给人看。

    只读一次库：`read_all` 之后在内存里算，页面刷新不会因为这层多打 9 次查询。
    """
    settings = conf or get_settings()
    groups = await read_all(session, conf=settings)
    views: dict[str, GroupView] = {}
    for kind in KINDS:
        page = groups[kind]
        env_base, env_model, env_key = _env_facts(settings, kind)
        if page.api_key:
            key_from = KEY_FROM_PAGE
        elif kind == "rerank" and groups["embed"].api_key:
            # 页面没填精排 key，但页面的向量那组填了 → 沿用（D-036）
            key_from = KEY_FROM_EMBED_PAGE
        elif env_key:
            key_from = KEY_FROM_ENV
        elif kind == "rerank" and settings.embed_api_key:
            key_from = KEY_FROM_EMBED_ENV
        else:
            key_from = KEY_FROM_NONE

        page_count = sum(1 for value in (page.base_url, page.model, page.api_key) if value)
        if page_count == len(FIELDS):
            source = SOURCE_PAGE
        elif page_count == 0:
            # 只看端点和密钥：模型名在 `Settings` 里有默认值（`gpt-4o-mini` / `bge-m3`），
            # 拿它当"`.env` 配过了"会给一行什么都没配的表标上"来源：.env"
            source = SOURCE_ENV if (env_base or env_key) else SOURCE_NONE
        else:
            source = SOURCE_MIXED

        views[kind] = GroupView(
            page=page,
            env_base_url=env_base,
            env_model=env_model,
            env_key_set=bool(env_key),
            base_url=page.base_url or env_base,
            model=page.model or env_model,
            key_from=key_from,
            source=source,
            ready=bool((page.base_url or env_base) and (page.model or env_model))
            and key_from != KEY_FROM_NONE,
        )
    return views


async def current_llm() -> tuple[str | None, str | None, str | None]:
    """给 `ai/gateway.py` 用：读页面上的对话模型配置，读不到就返回三个 `None`。

    自己开一个短会话（网关不能要求调用方传 session）；**在发请求之前就关掉**，
    不违反"LLM 调用不进事务"（plan §5 红线）。
    """
    from app.core.db import session_scope

    try:
        async with session_scope() as session:
            group = await read_group(session, "llm")
    except Exception:  # 配置表坏了 / 库连不上：退回 .env，绝不让对话起不来
        logger.warning("读取页面模型配置失败，退回 .env", exc_info=True)
        return None, None, None
    return group.base_url, group.api_key, group.model


def apply(conf: Settings, groups: dict[str, GroupConfig]) -> Settings:
    """把页面上的值盖到配置上，返回副本。空值不覆盖（.env 仍然说了算）。"""
    update: dict[str, object] = {}
    for kind, group in groups.items():
        if group.base_url:
            update[f"{kind}_base_url"] = group.base_url
        if group.api_key:
            update[f"{kind}_api_key"] = group.api_key
        if group.model:
            # 页面上这张表填的是**云端**模型名：向量/精排的本地模型名另有字段（D-037），
            # 写进 `{kind}_model` 会让"切到 local 时显示成 qwen"重演
            update["llm_model" if kind == "llm" else f"{kind}_remote_model"] = group.model
    return conf.model_copy(update=update) if update else conf


def inherit_rerank_key(conf: Settings) -> Settings:
    """精排没配密钥时**沿用向量那组的**。

    同一个供应商（百炼）一串 key 同时管向量与精排，让人把它粘两遍既蠢又容易粘错
    （2026-12 用户的反馈原话是"一个 key 可以同时请求到两种"）。
    **只继承 `api_key`**，不继承端点和模型名：
    - 端点是两条不同的路径（向量是 `.../compatible-mode/v1` + 代码拼 `/embeddings`，
      精排是完整的 `.../services/rerank/text-rerank/text-rerank`）；
    - 模型名一个是向量模型、一个是精排模型，永远不可能相同。

    两组各自填了就以各自为准（`.env` 与页面都是这个顺序，因为都在这之前套完了）。
    """
    if conf.rerank_api_key or not conf.embed_api_key:
        return conf
    return conf.model_copy(update={"rerank_api_key": conf.embed_api_key})


async def read_effective_group(
    session: AsyncSession, kind: str, *, conf: Settings | None = None
) -> GroupConfig:
    """**真正在跑的那一组**：页面值优先、缺的用 `.env`、精排 key 可沿用向量那组。

    给"连通性测试"用。之前这里只做页面内的 key 继承（`read_group_with_inherit`），
    于是 `.env` 配好、页面没存过的时候点测试会得到"还没填端点"——明明能跑，
    这张表唯一的自检入口却哑着（D-039）。现在与 `providers.resolve()` 同一个顺序：
    `apply()` 之后再 `inherit_rerank_key()`。
    """
    settings = conf or get_settings()
    groups = await read_all(session, conf=settings)
    merged = inherit_rerank_key(apply(settings, groups))
    if kind == "llm":
        base, model, key = merged.llm_base_url, merged.llm_model, merged.llm_api_key
    elif kind == "embed":
        base = merged.embed_base_url
        model = merged.embed_remote_model or merged.embed_model
        key = merged.embed_api_key
    else:
        base = merged.rerank_base_url
        model = merged.rerank_remote_model or merged.rerank_model
        key = merged.rerank_api_key
    page = groups[kind]
    return GroupConfig(
        base_url=(base or "").strip() or None,
        api_key=(key or "").strip() or None,
        model=(model or "").strip() or None,
        api_key_set=page.api_key_set,
        api_key_masked=mask(key),
        undecryptable=page.undecryptable,
    )


async def save_group(
    session: AsyncSession,
    *,
    kind: str,
    base_url: str,
    api_key: str,
    model: str,
    updated_by: int,
) -> list[str]:
    """写一组。**`api_key` 留空 = 保持原值**；返回给人看的改动摘要（不含明文）。"""
    if kind not in KINDS:
        raise BadRequestError(f"不认识的模型分组：{kind}")
    conf = get_settings()
    changes: list[str] = []

    values = {
        "base_url": (base_url or "").strip(),
        "model": (model or "").strip(),
        "api_key": (api_key or "").strip(),
    }
    if values["base_url"]:
        values["base_url"] = check_url(values["base_url"], label=f"{KIND_LABELS[kind]}端点")
    if len(values["model"]) > 64:
        raise BadRequestError("模型名最多 64 个字符")

    for field in FIELDS:
        value = values[field]
        if not value:
            continue  # 空 = 不动这一项
        is_secret = field == "api_key"
        stored = encrypt(value, secret_key=conf.secret_key) if is_secret else value
        changed = await config_service.upsert_config(
            session,
            key=config_key(kind, field),
            value=stored,
            value_type=VALUE_STR,
            name=f"{KIND_LABELS[kind]}{FIELD_LABELS[field]}",
            group_code=GROUP_AI,
            remark="密钥以密文存库，接口只回显尾 4 位（D-029）" if is_secret else None,
            updated_by=updated_by,
            is_secret=is_secret,
        )
        if changed:
            shown = mask(value) if is_secret else value
            changes.append(f"{KIND_LABELS[kind]}{FIELD_LABELS[field]} → {shown}")
    return changes


def _build_probe(kind: str, *, url: str, api_key: str, model: str) -> tuple[str, dict[str, object]]:
    """按 OpenAI 兼容的形状造最小请求。精排不是 OpenAI 形状，单独一支。"""
    base = url.rstrip("/")
    if kind == "llm":
        return (
            f"{base}/chat/completions",
            {
                "model": model,
                "messages": [{"role": "user", "content": "ping"}],
                "max_tokens": 1,
                "stream": False,
            },
        )
    if kind == "embed":
        return f"{base}/embeddings", {"model": model, "input": ["ping"]}
    # 精排：`base_url` 本身就是**完整端点**（见 app/kb/rerank.py 的说明）。
    # 同样不发 `return_documents`——qwen3.7-text-rerank 不支持（2026-12 实测口径）
    return url, {
        "model": model,
        "input": {"query": "ping", "documents": ["ping", "pong"]},
        "parameters": {"top_n": 1},
    }


async def test_connection(kind: str, group: GroupConfig) -> dict[str, object]:
    """用这组配置发一次最小请求。**只验证"能不能通"，不验证回答质量。**

    三条限制落在 `check_url` 与这里的客户端参数上：只 http(s)、5 秒超时、不跟随重定向。
    `trust_env=False`：dev 常带 HTTP_PROXY，本机 ollama / 内网 vLLM 会被代理劫走。
    """
    label = KIND_LABELS.get(kind, kind)
    if not group.base_url:
        raise BadRequestError(f"还没填{label}的端点")
    if not group.model:
        raise BadRequestError(f"还没填{label}的模型名")
    if not group.api_key:
        raise BadRequestError(f"还没填{label}的密钥")

    url = check_url(group.base_url, label=f"{label}端点")
    path, payload = _build_probe(kind, url=url, api_key=group.api_key, model=group.model)
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {group.api_key}"}

    began = time.perf_counter()
    try:
        async with httpx.AsyncClient(
            timeout=PROBE_TIMEOUT_SECONDS,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = await client.post(path, json=payload, headers=headers)
    except httpx.TimeoutException:
        return {
            "ok": False,
            "message": f"{int(PROBE_TIMEOUT_SECONDS)} 秒内没有响应（网络不通，或端点不认这个路径）",
            "latency_ms": int((time.perf_counter() - began) * 1000),
        }
    except httpx.HTTPError as exc:
        return {
            "ok": False,
            "message": f"请求失败：{type(exc).__name__}",
            "latency_ms": int((time.perf_counter() - began) * 1000),
        }

    latency = int((time.perf_counter() - began) * 1000)
    if 300 <= response.status_code < 400:
        return {
            "ok": False,
            "message": f"端点返回 {response.status_code} 重定向；按规则不跟随，请直接填最终地址",
            "status_code": response.status_code,
            "latency_ms": latency,
        }
    if response.status_code in (401, 403):
        return {
            "ok": False,
            "message": (
                f"密钥被拒绝（HTTP {response.status_code}）："
                "检查 key 是否有效、这个 key 有没有该模型的权限"
            ),
            "status_code": response.status_code,
            "latency_ms": latency,
        }
    if response.status_code != 200:
        return {
            "ok": False,
            "message": f"端点返回 HTTP {response.status_code}：{response.text[:120]}",
            "status_code": response.status_code,
            "latency_ms": latency,
        }
    return {
        "ok": True,
        "message": f"连通正常（{latency} ms）",
        "status_code": 200,
        "latency_ms": latency,
    }
