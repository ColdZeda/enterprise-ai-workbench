"""模型网关：**业务代码唯一允许调用模型的地方**。

三条铁律：

1. 业务代码不直接碰 `httpx` / SDK，只能走 `chat()`。这样"是否降级""是否记账"
   只有一处实现，不会某个新接口忘了写台账。
2. **本函数不接收 `AsyncSession`**——签名上就没有数据库，所以模型调用不可能在事务里。
   调用方必须先取完数据、结束只读事务，再来这里（见 `services/assistant.py`）。
3. **永不向上抛异常**。无端点、超时、HTTP 错误、返回体不合法，一律降级为规则引擎，
   并带上 `fallback_reason` 记账。演示时网络挂了也要能演完。

日志只记场景、供应商、token、耗时；**不记 prompt 原文**（可能含供应商报价与客户信息）。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Final, Literal

import httpx

from app.ai.scenes import Scene
from app.core.config import get_settings
from app.core.logging import get_logger
from app.services import ai_config

logger = get_logger(__name__)

Provider = Literal["real", "rule"]

# 降级原因，前端与台账都用这几个稳定字符串
REASON_NO_ENDPOINT: Final = "no_endpoint"
REASON_TIMEOUT: Final = "timeout"
REASON_BAD_RESPONSE: Final = "bad_response"


@dataclass(frozen=True, slots=True)
class ToolCall:
    id: str
    name: str
    arguments_raw: str

    def arguments(self) -> dict[str, Any]:
        """解析模型给的工具参数。解析不出来就当空参数，交给工具自己校验。"""
        try:
            parsed = json.loads(self.arguments_raw or "{}")
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}


@dataclass(frozen=True, slots=True)
class ChatResult:
    content: str | None
    tool_calls: tuple[ToolCall, ...] = field(default_factory=tuple)
    provider: Provider = "rule"
    model: str | None = None
    fallback_reason: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_ms: int = 0

    @property
    def degraded(self) -> bool:
        return self.provider == "rule"


def _fallback(cost_ms: int, reason: str) -> ChatResult:
    """降级结果：`content=None` 表示"没有模型意见"，由调用方用规则引擎补。"""
    return ChatResult(
        content=None,
        provider="rule",
        fallback_reason=reason,
        cost_ms=cost_ms,
    )


async def chat(
    *,
    scene: Scene,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
) -> ChatResult:
    settings = get_settings()
    started = time.perf_counter()

    # 页面上的「模型接入」优先于 .env（D-029）。读不到就退回 .env——
    # 配置表坏了不该让对话起不来，更不能把"没配模型"和"读不到配置"混成一句话。
    page_base_url, page_api_key, page_model = await ai_config.current_llm()
    base_url = (page_base_url or settings.llm_base_url or "").strip()
    api_key = (page_api_key or settings.llm_api_key or "").strip()
    model = (page_model or settings.llm_model).strip()

    if not base_url or not api_key:
        logger.info("场景 %s 走规则降级（未配置模型端点）", scene)
        return _fallback(0, REASON_NO_ENDPOINT)

    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": settings.llm_temperature,
        "max_tokens": settings.llm_max_tokens,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"

    url = base_url.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client:
            response = await client.post(url, json=payload, headers=headers)
    except httpx.TimeoutException:
        logger.warning("场景 %s 模型超时，降级", scene)
        return _fallback(int((time.perf_counter() - started) * 1000), REASON_TIMEOUT)
    except httpx.HTTPError as exc:
        logger.warning("场景 %s 模型调用失败（%s），降级", scene, type(exc).__name__)
        return _fallback(
            int((time.perf_counter() - started) * 1000), f"transport_{type(exc).__name__}"
        )

    cost_ms = int((time.perf_counter() - started) * 1000)
    if response.status_code != 200:
        logger.warning("场景 %s 模型返回 %s，降级", scene, response.status_code)
        return _fallback(cost_ms, f"http_{response.status_code}")

    try:
        body = response.json()
        message = body["choices"][0]["message"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError):
        logger.warning("场景 %s 模型返回体不合法，降级", scene)
        return _fallback(cost_ms, REASON_BAD_RESPONSE)

    usage = body.get("usage") or {}
    raw_calls = message.get("tool_calls") or []
    tool_calls = tuple(
        ToolCall(
            id=str(call.get("id", "")),
            name=str((call.get("function") or {}).get("name", "")),
            arguments_raw=str((call.get("function") or {}).get("arguments", "")),
        )
        for call in raw_calls
        if isinstance(call, dict)
    )

    content = message.get("content")
    logger.info(
        "场景 %s 模型返回 provider=real tools=%d tokens=%s+%s cost=%sms",
        scene,
        len(tool_calls),
        usage.get("prompt_tokens", 0),
        usage.get("completion_tokens", 0),
        cost_ms,
    )
    return ChatResult(
        content=content if isinstance(content, str) else None,
        tool_calls=tool_calls,
        provider="real",
        model=settings.llm_model,
        fallback_reason=None,
        prompt_tokens=int(usage.get("prompt_tokens") or 0),
        completion_tokens=int(usage.get("completion_tokens") or 0),
        cost_ms=cost_ms,
    )
