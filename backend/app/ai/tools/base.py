"""工具定义与上下文。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.policy import ToolPolicy
from app.core.principal import Principal

ToolHandler = Callable[["ToolContext", dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass(frozen=True, slots=True)
class ToolContext:
    """工具能拿到的东西：**一个会话 + 一个登录者**，仅此而已。

    刻意不给 `Request`、不给裸 `Engine`：工具不该能看到 HTTP 头、也不该另开事务绕开
    调用方的边界。
    """

    session: AsyncSession
    principal: Principal


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    policy: ToolPolicy
    menu_code: str
    description: str
    # OpenAI function calling 的 parameters 片段（JSON Schema）
    parameters: dict[str, Any]
    handler: ToolHandler

    def to_openai(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }
