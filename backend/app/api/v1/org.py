"""组织接口：部门、角色、员工。

准入分两层，缺一不可：
- **菜单码**（`require_menu`）：能不能进这个页面。
- **数据范围**（服务层 `apply_scope` / `ensure_visible`）：进去能看到哪几行。

角色的写操作额外要求超管——角色决定数据范围与菜单码，允许非超管改角色
等于允许他给自己提权。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import require_menu
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.schemas.common import OkResult, PageResult
from app.schemas.org import (
    DeptIn,
    DeptOut,
    DeptUpdate,
    RoleIn,
    RoleOut,
    RoleUpdate,
    UserIn,
    UserOut,
    UserQuery,
    UserResetPasswordIn,
    UserUpdate,
)
from app.services import org as org_service

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
DeptAccess = Annotated[Principal, Depends(require_menu(Menu.DEPT))]
RoleAccess = Annotated[Principal, Depends(require_menu(Menu.ROLE))]
UserAccess = Annotated[Principal, Depends(require_menu(Menu.USER))]


# ------------------------------------------------------------------ 部门


@router.get("/depts", response_model=ApiEnvelope, summary="部门列表")
async def list_depts(principal: DeptAccess, session: SessionDep) -> ApiEnvelope:
    depts = await org_service.list_depts(session, principal)
    return ok([DeptOut.model_validate(d).model_dump() for d in depts])


@router.post("/depts", response_model=ApiEnvelope, summary="新建部门")
async def create_dept(payload: DeptIn, principal: DeptAccess, session: SessionDep) -> ApiEnvelope:
    dept = await org_service.create_dept(session, principal, payload)
    return ok(DeptOut.model_validate(dept).model_dump())


@router.put("/depts/{dept_id}", response_model=ApiEnvelope, summary="修改部门")
async def update_dept(
    dept_id: int, payload: DeptUpdate, principal: DeptAccess, session: SessionDep
) -> ApiEnvelope:
    dept = await org_service.update_dept(session, principal, dept_id, payload)
    return ok(DeptOut.model_validate(dept).model_dump())


@router.delete("/depts/{dept_id}", response_model=ApiEnvelope, summary="删除部门")
async def delete_dept(dept_id: int, principal: DeptAccess, session: SessionDep) -> ApiEnvelope:
    await org_service.delete_dept(session, principal, dept_id)
    return ok(OkResult().model_dump())


# ------------------------------------------------------------------ 角色


@router.get("/roles", response_model=ApiEnvelope, summary="角色列表")
async def list_roles(principal: RoleAccess, session: SessionDep) -> ApiEnvelope:
    roles = await org_service.list_roles(session, principal)
    return ok([RoleOut.model_validate(org_service.role_to_out(r)).model_dump() for r in roles])


@router.post("/roles", response_model=ApiEnvelope, summary="新建角色（仅超管）")
async def create_role(payload: RoleIn, principal: RoleAccess, session: SessionDep) -> ApiEnvelope:
    principal.require_super()
    data = await org_service.create_role(session, principal, payload)
    return ok(RoleOut.model_validate(data).model_dump())


@router.put("/roles/{role_id}", response_model=ApiEnvelope, summary="修改角色")
async def update_role(
    role_id: int, payload: RoleUpdate, principal: RoleAccess, session: SessionDep
) -> ApiEnvelope:
    data = await org_service.update_role(session, principal, role_id, payload)
    return ok(RoleOut.model_validate(data).model_dump())


@router.delete("/roles/{role_id}", response_model=ApiEnvelope, summary="删除角色（仅超管）")
async def delete_role(role_id: int, principal: RoleAccess, session: SessionDep) -> ApiEnvelope:
    principal.require_super()
    await org_service.delete_role(session, principal, role_id)
    return ok(OkResult().model_dump())


# ------------------------------------------------------------------ 员工


@router.get("/users", response_model=ApiEnvelope, summary="员工列表（按数据范围过滤）")
async def list_users(
    principal: UserAccess,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    keyword: Annotated[str | None, Query(max_length=50)] = None,
    dept_id: Annotated[int | None, Query()] = None,
    status: Annotated[int | None, Query(ge=0, le=1)] = None,
) -> ApiEnvelope:
    query = UserQuery(keyword=keyword, dept_id=dept_id, status=status)
    users, total = await org_service.list_users(
        session, principal, query, page=page, page_size=page_size
    )
    result = PageResult[UserOut](
        items=[UserOut.model_validate(org_service.user_to_out(u)) for u in users],
        total=total,
        page=page,
        page_size=page_size,
    )
    return ok(result.model_dump())


@router.post("/users", response_model=ApiEnvelope, summary="新建员工")
async def create_user(payload: UserIn, principal: UserAccess, session: SessionDep) -> ApiEnvelope:
    user = await org_service.create_user(session, principal, payload)
    return ok(UserOut.model_validate(org_service.user_to_out(user)).model_dump())


@router.get("/users/{user_id}", response_model=ApiEnvelope, summary="员工详情")
async def get_user(user_id: int, principal: UserAccess, session: SessionDep) -> ApiEnvelope:
    user = await org_service.get_user(session, principal, user_id)
    return ok(UserOut.model_validate(org_service.user_to_out(user)).model_dump())


@router.put("/users/{user_id}", response_model=ApiEnvelope, summary="修改员工")
async def update_user(
    user_id: int, payload: UserUpdate, principal: UserAccess, session: SessionDep
) -> ApiEnvelope:
    user = await org_service.update_user(session, principal, user_id, payload)
    return ok(UserOut.model_validate(org_service.user_to_out(user)).model_dump())


@router.post("/users/{user_id}/reset-password", response_model=ApiEnvelope, summary="重置员工口令")
async def reset_password(
    user_id: int,
    payload: UserResetPasswordIn,
    principal: UserAccess,
    session: SessionDep,
) -> ApiEnvelope:
    await org_service.reset_user_password(session, principal, user_id, payload.new_password)
    return ok({"relogin_required": True})


@router.delete("/users/{user_id}", response_model=ApiEnvelope, summary="删除员工")
async def delete_user(user_id: int, principal: UserAccess, session: SessionDep) -> ApiEnvelope:
    await org_service.delete_user(session, principal, user_id)
    return ok(OkResult().model_dump())
