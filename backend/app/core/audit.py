"""请求级审计上下文：业务写一句话，中间件负责落库。

**为什么用 `request.state` 而不是 contextvar**：`BaseHTTPMiddleware` 把下游应用跑在子任务里，
子任务里 `set` 的 contextvar **不会**回流给中间件（子任务拿到的是上下文副本）。
`scope["state"]` 是同一个 dict，跨任务是共享的，所以只有它能从接口传回中间件。

接口里不写也没关系：中间件会按 `method` + 路径段给一个默认的 module/action，
宁可记一条粗糙的，也别漏记一条。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from starlette.requests import Request

from app.core.logging import redact

# detail 是给人看的一句话，超过这个长度说明有人把整个 payload 塞进来了
MAX_DETAIL: Final = 2000

_METHOD_ACTION: Final[dict[str, str]] = {
    "POST": "create",
    "PUT": "update",
    "PATCH": "update",
    "DELETE": "delete",
}


def set_actor(request: Request, *, user_id: int, username: str) -> None:
    """由 `get_principal()` 调用：把"谁在操作"放进 scope，供中间件写日志用。"""
    request.scope.setdefault("state", {})
    request.scope["state"]["audit_actor"] = (user_id, username)


def set_detail(
    request: Request,
    detail: str | None,
    *,
    module: str | None = None,
    action: str | None = None,
    target_type: str | None = None,
    target_id: int | None = None,
) -> None:
    """业务补一句人话（"审批门槛 5000 → 8000"）。`detail` 会先脱敏再截断。"""
    state = request.scope.setdefault("state", {})
    if detail:
        state["audit_detail"] = redact(detail)[:MAX_DETAIL]
    if module:
        state["audit_module"] = module
    if action:
        state["audit_action"] = action
    if target_type:
        state["audit_target_type"] = target_type
    if target_id is not None:
        state["audit_target_id"] = int(target_id)


@dataclass(frozen=True, slots=True)
class AuditInfo:
    """中间件要落库的那几个字段。用 dataclass 而不是 dict，免得 mypy 满屏 object。"""

    user_id: int
    username: str
    module: str
    action: str
    target_type: str | None
    target_id: int | None
    detail: str | None


def read(request: Request) -> AuditInfo:
    """中间件用：取本次请求攒下的审计信息。缺的字段由调用方补默认值。"""
    state: dict[str, object] = request.scope.get("state") or {}
    actor = state.get("audit_actor")
    raw_user_id, raw_username = actor if isinstance(actor, tuple) else (0, "")
    # 路径第二段就是域（/api/v1/settings/configs -> settings）
    parts = [p for p in request.url.path.split("/") if p]
    raw_module = state.get("audit_module")
    module = raw_module if isinstance(raw_module, str) else (parts[2] if len(parts) > 2 else "")
    raw_action = state.get("audit_action")
    action = (
        raw_action
        if isinstance(raw_action, str)
        else _METHOD_ACTION.get(request.method, request.method.lower())
    )
    raw_target_type = state.get("audit_target_type")
    raw_target_id = state.get("audit_target_id")
    raw_detail = state.get("audit_detail")
    return AuditInfo(
        user_id=int(raw_user_id) if isinstance(raw_user_id, int) else 0,
        username=str(raw_username),
        module=module,
        action=action,
        target_type=raw_target_type if isinstance(raw_target_type, str) else None,
        target_id=raw_target_id if isinstance(raw_target_id, int) else None,
        detail=raw_detail if isinstance(raw_detail, str) else None,
    )
