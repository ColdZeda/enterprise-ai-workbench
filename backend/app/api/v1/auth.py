"""认证接口：登录、退出、刷新、改密、当前用户。

**登录态只在 Cookie 里**：接口响应体永远不含 token，前端也拿不到——
这样 XSS 拿不到令牌，只是"能发请求"，而写请求还要过 CSRF 与权限。
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.cookies import (
    clear_auth_cookies,
    rotate_csrf_cookie,
    set_auth_cookies,
)
from app.core.db import get_session
from app.core.deps import PrincipalDep, compute_principal
from app.core.errors import UnauthorizedError
from app.core.ids import parse_id_list
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.core.security import TokenError, create_token, decode_token, new_csrf_token
from app.models.base import STATUS_ENABLED
from app.models.org import Role, User
from app.schemas.auth import ChangePasswordIn, LoginIn, LoginOut, MeOut, UserProfile
from app.schemas.common import OkResult
from app.services import auth as auth_service

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]


def _client_ip(request: Request) -> str:
    # 没上反向代理时不信任 X-Forwarded-For（可伪造），直接用对端地址
    return request.client.host if request.client else "unknown"


async def _user_profile(session: AsyncSession, user: User) -> UserProfile:
    """User + 角色名。个人中心的「所属角色」要显示中文名，不是 role_ids。"""
    profile = UserProfile.model_validate(user)
    role_ids = parse_id_list(user.role_ids)
    if not role_ids:
        return profile
    result = await session.execute(select(Role.name).where(Role.id.in_(role_ids)))
    return profile.model_copy(update={"role_names": list(result.scalars().all())})


@router.post("/login", response_model=ApiEnvelope, summary="登录")
async def login(
    payload: LoginIn,
    request: Request,
    response: Response,
    session: SessionDep,
) -> ApiEnvelope:
    user = await auth_service.authenticate(
        session,
        username=payload.username,
        password=payload.password,
        client_ip=_client_ip(request),
    )
    principal = await compute_principal(session, user)

    access, _ = create_token(user.id, user.token_version, "access")
    refresh, _ = create_token(user.id, user.token_version, "refresh")
    csrf = new_csrf_token()
    set_auth_cookies(response, access=access, refresh=refresh, csrf=csrf)

    return ok(
        LoginOut(
            user=await _user_profile(session, user),
            menu_codes=sorted(principal.menu_codes),
            data_scope=principal.data_scope,
            csrf_token=csrf,
        ).model_dump()
    )


@router.post("/logout", response_model=ApiEnvelope, summary="退出登录")
async def logout(
    principal: PrincipalDep,
    response: Response,
    session: SessionDep,
) -> ApiEnvelope:
    user = await session.get(User, principal.user_id)
    if user is not None:
        # 撤销粒度是"该用户全部设备"：token_version +1
        await auth_service.revoke_sessions(session, user)
    clear_auth_cookies(response)
    return ok(OkResult().model_dump())


@router.get("/me", response_model=ApiEnvelope, summary="当前登录用户")
async def me(principal: PrincipalDep, session: SessionDep) -> ApiEnvelope:
    user = await session.get(User, principal.user_id)
    if user is None:
        raise UnauthorizedError("账号不存在")
    return ok(
        MeOut(
            user=await _user_profile(session, user),
            menu_codes=sorted(principal.menu_codes),
            data_scope=principal.data_scope,
        ).model_dump()
    )


@router.post("/refresh", response_model=ApiEnvelope, summary="续期")
async def refresh(request: Request, response: Response, session: SessionDep) -> ApiEnvelope:
    settings = get_settings()
    token = request.cookies.get(settings.refresh_cookie_name)
    if not token:
        raise UnauthorizedError("缺少续期凭证")

    payload = decode_token(token, expected_type="refresh")
    user = await session.get(User, payload.user_id)
    if user is None or user.status != STATUS_ENABLED:
        raise UnauthorizedError("账号不可用")
    if user.token_version != payload.version:
        raise TokenError("登录状态已失效，请重新登录")

    principal: Principal = await compute_principal(session, user)
    access, _ = create_token(user.id, user.token_version, "access")
    new_refresh, _ = create_token(user.id, user.token_version, "refresh")
    csrf = new_csrf_token()
    set_auth_cookies(response, access=access, refresh=new_refresh, csrf=csrf)
    return ok(
        {
            "menu_codes": sorted(principal.menu_codes),
            "data_scope": principal.data_scope,
            "csrf_token": csrf,
        }
    )


@router.post("/change-password", response_model=ApiEnvelope, summary="修改自己的口令")
async def change_password(
    payload: ChangePasswordIn,
    principal: PrincipalDep,
    response: Response,
    session: SessionDep,
) -> ApiEnvelope:
    user = await session.get(User, principal.user_id)
    if user is None:
        raise UnauthorizedError("账号不存在")
    await auth_service.change_password(
        session,
        user,
        old_password=payload.old_password,
        new_password=payload.new_password,
    )
    # 改密后必须重新登录：清 cookie，旧令牌因 token_version 变化全部失效
    clear_auth_cookies(response)
    data: dict[str, Any] = {"relogin_required": True}
    return ok(data)


@router.post("/csrf", response_model=ApiEnvelope, summary="重新获取 CSRF 令牌")
async def issue_csrf(principal: PrincipalDep, response: Response) -> ApiEnvelope:
    """前端 cookie 异常丢失时用它恢复，不重新登录。"""
    csrf = new_csrf_token()
    rotate_csrf_cookie(response, csrf)
    return ok({"csrf_token": csrf})
