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
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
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


async def read_group_with_inherit(
    session: AsyncSession, kind: str, *, conf: Settings | None = None
) -> GroupConfig:
    """给"连通性测试"用：精排的 key 留空时，拿向量那组的来测。

    不然页面会出现"向量那组明明能用、精排却说我还没填密钥"的自相矛盾。
    """
    group = await read_group(session, kind, conf=conf)
    if kind != "rerank" or group.api_key:
        return group
    embed = await read_group(session, "embed", conf=conf)
    if not embed.api_key:
        return group
    return replace(
        group,
        api_key=embed.api_key,
        api_key_set=True,
        api_key_masked=embed.api_key_masked,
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
