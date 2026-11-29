"""工具注册表：**策略与权限的唯一真相来源**。

模型只能从"这次会话允许的工具"里挑，挑不到就返回 400/403；
返回值里的 `policy` 也只由这里给出，模型说了不算（plan §5.2）。
"""

from __future__ import annotations

from typing import Any

from app.ai.policy import ToolPolicy, assert_policy_allowed
from app.ai.scenes import Scene, tools_of
from app.ai.tools.base import ToolContext, ToolSpec
from app.core.errors import BadRequestError, ForbiddenError
from app.core.principal import Principal

_TOOLS: dict[str, ToolSpec] = {}


def register(spec: ToolSpec) -> None:
    """注册即校验：`write` 档在这里就进不来。"""
    assert_policy_allowed(spec.policy)
    if spec.name in _TOOLS:
        raise RuntimeError(f"工具重名：{spec.name}")
    _TOOLS[spec.name] = spec


def all_tools() -> dict[str, ToolSpec]:
    return dict(_TOOLS)


def get(name: str) -> ToolSpec:
    spec = _TOOLS.get(name)
    if spec is None:
        raise BadRequestError(f"未注册的工具：{name}")
    return spec


def allowed_for(scene: Scene, principal: Principal) -> list[ToolSpec]:
    """场景允许 ∩ 用户有权限。两层都过才算"这个工具本次可用"。"""
    return [
        _TOOLS[name]
        for name in tools_of(scene)
        if name in _TOOLS and principal.has_any_menu((_TOOLS[name].menu_code,))
    ]


def openai_tools(scene: Scene, principal: Principal) -> list[dict[str, Any]]:
    return [spec.to_openai() for spec in allowed_for(scene, principal)]


async def invoke(
    name: str, args: dict[str, Any], ctx: ToolContext, *, scene: Scene
) -> dict[str, Any]:
    """执行工具。三道闸：场景白名单 → 菜单码 → 策略。"""
    spec = get(name)

    if name not in tools_of(scene):
        raise ForbiddenError(f"场景 {scene} 不允许调用工具 {name}")
    if not ctx.principal.has_any_menu((spec.menu_code,)):
        raise ForbiddenError(f"没有调用 {name} 的权限（需要菜单码 {spec.menu_code}）")
    # 走到这里 policy 必然已通过 register 校验；再判一次是为了防"后期有人绕过 register 直接塞"
    if spec.policy is ToolPolicy.WRITE:
        raise ForbiddenError("write 档不实现")

    return await spec.handler(ctx, args)
