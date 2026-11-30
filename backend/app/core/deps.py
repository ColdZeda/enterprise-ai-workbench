"""FastAPI 依赖：数据库会话、当前登录者、功能权限。

顺序说明：`get_principal` 只认 **access** 令牌（refresh 不能直接当登录态用）；
令牌里的 `ver` 必须与库里 `token_version` 一致，退出/改密/禁用后旧令牌立即作废。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import get_settings
from app.core.db import get_session
from app.core.errors import UnauthorizedError
from app.core.ids import parse_code_list, parse_id_list
from app.core.principal import Principal
from app.core.security import TokenError, decode_token
from app.models.base import DATA_SCOPE_SELF, STATUS_ENABLED
from app.models.org import Role, User
from app.models.partner import PartnerConfig

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def compute_principal(session: AsyncSession, user: User) -> Principal:
    """基于角色并集算出菜单码与数据范围。

    数据范围取**最宽**的那个角色：一个采购员同时是部门主管时，按主管看。
    多角色口径要写死在一处，否则列表和详情会算出不同答案。

    **合伙人分权也在这里并进来**（`plan-changes.md` D-016.3）：
    参照项目把 `partner_config.menu_codes` / `data_scope` 存进库却从不读，配置页等于摆设。
    我们的口径是「只放大不缩小」——取 `max(角色, 合伙人)`，菜单码求并集。
    """
    codes: set[str] = set()
    data_scope = DATA_SCOPE_SELF
    role_ids = parse_id_list(user.role_ids)
    if role_ids:
        result = await session.execute(
            select(Role).where(Role.id.in_(role_ids), Role.status == STATUS_ENABLED)
        )
        for role in result.scalars().all():
            codes.update(parse_code_list(role.menu_codes))
            data_scope = max(data_scope, role.data_scope)

    partner = (
        await session.execute(
            select(PartnerConfig).where(PartnerConfig.user_id == user.id, PartnerConfig.enable == 1)
        )
    ).scalar_one_or_none()
    if partner is not None:
        codes.update(parse_code_list(partner.menu_codes))
        data_scope = max(data_scope, partner.data_scope)

    return Principal(
        user_id=user.id,
        username=user.username,
        real_name=user.real_name,
        dept_id=user.dept_id,
        is_super=user.is_super,
        data_scope=data_scope,
        menu_codes=frozenset(codes),
        token_version=user.token_version,
    )


async def get_principal(request: Request, session: SessionDep) -> Principal:
    settings = get_settings()
    token = request.cookies.get(settings.access_cookie_name)
    if not token:
        raise UnauthorizedError("未登录")

    payload = decode_token(token, expected_type="access")
    user = await session.get(User, payload.user_id)
    if user is None:
        raise TokenError("账号不存在")
    if user.status != STATUS_ENABLED:
        raise UnauthorizedError("账号已被禁用")
    if user.token_version != payload.version:
        raise TokenError("登录状态已失效，请重新登录")
    principal = await compute_principal(session, user)
    # 审计用：把"谁在操作"放进 scope，中间件写 sys_oper_log 时取（见 core/audit.py）
    audit.set_actor(request, user_id=user.id, username=user.username)
    return principal


PrincipalDep = Annotated[Principal, Depends(get_principal)]


def require_menu(*codes: str) -> Callable[[Principal], Awaitable[Principal]]:
    """功能权限依赖工厂：任一菜单码命中即可（等价参照的 `@RequireMenu` 多码取或）。"""

    async def _dependency(principal: PrincipalDep) -> Principal:
        principal.require_menu(*codes)
        return principal

    return _dependency
