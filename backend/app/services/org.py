"""组织业务规则：部门、角色、员工。

两条安全规则贯穿全文，不是"顺手加的"：

1. **不能授予自己没有的权限**（防提权）。只有超管能分配任意角色；
   非超管分配角色时，角色里的每个菜单码都必须是他自己有的。
2. **不能删自己、不能停自己、不能把最后一个超管弄没**。否则系统会变成没人能管。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.core.ids import join_list, parse_code_list, parse_id_list
from app.core.menus import ALL_MENU_CODES
from app.core.principal import Principal
from app.core.scope import apply_scope, ensure_visible
from app.core.security import hash_password
from app.models.base import STATUS_ENABLED
from app.models.org import Department, Role, User
from app.schemas.org import (
    DeptIn,
    DeptUpdate,
    RoleIn,
    RoleUpdate,
    UserIn,
    UserQuery,
    UserUpdate,
)

# ------------------------------------------------------------------ 部门


def _dept_scope(stmt: Select[Any], principal: Principal) -> Select[Any]:
    # 部门表没有 owner 概念，本人口径下只能看到自己所在部门
    return apply_scope(stmt, principal, entity=Department, owner_field="id", dept_field="id")


async def list_depts(session: AsyncSession, principal: Principal) -> list[Department]:
    stmt = select(Department).order_by(Department.sort_order, Department.id)
    result = await session.execute(_dept_scope(stmt, principal))
    return list(result.scalars().all())


async def get_dept(session: AsyncSession, principal: Principal, dept_id: int) -> Department:
    dept = await session.get(Department, dept_id)
    if dept is None:
        raise NotFoundError("部门不存在")
    if not ensure_visible(principal, dept_id=dept.id, owner_id=dept.id):
        # 越权与不存在返回同一个 404：不泄露"这个 ID 存在但不是你的"
        raise NotFoundError("部门不存在")
    return dept


async def _assert_dept_unique(
    session: AsyncSession, *, code: str, exclude_id: int | None = None
) -> None:
    stmt = select(Department.id).where(Department.code == code)
    if exclude_id is not None:
        stmt = stmt.where(Department.id != exclude_id)
    if (await session.execute(stmt)).scalar_one_or_none() is not None:
        raise ConflictError(f"部门编码 {code} 已存在")


async def _assert_parent_ok(
    session: AsyncSession, *, parent_id: int | None, self_id: int | None = None
) -> None:
    if parent_id is None:
        return
    if self_id is not None and parent_id == self_id:
        raise BadRequestError("上级部门不能是自己")
    seen: set[int] = set()
    current: int | None = parent_id
    while current is not None:
        if current in seen:
            raise BadRequestError("部门层级存在循环引用")
        seen.add(current)
        parent = await session.get(Department, current)
        if parent is None:
            raise BadRequestError("上级部门不存在")
        if self_id is not None and parent.id == self_id:
            raise BadRequestError("不能把自己的下级部门设为上级")
        current = parent.parent_id


async def create_dept(session: AsyncSession, principal: Principal, data: DeptIn) -> Department:
    await _assert_dept_unique(session, code=data.code)
    await _assert_parent_ok(session, parent_id=data.parent_id)
    if data.leader_id is not None and await session.get(User, data.leader_id) is None:
        raise BadRequestError("负责人不存在")
    dept = Department(
        name=data.name,
        code=data.code,
        parent_id=data.parent_id,
        sort_order=data.sort_order,
        leader_id=data.leader_id,
        status=data.status,
        remark=data.remark,
    )
    session.add(dept)
    await session.commit()
    await session.refresh(dept)
    return dept


async def update_dept(
    session: AsyncSession, principal: Principal, dept_id: int, data: DeptUpdate
) -> Department:
    dept = await get_dept(session, principal, dept_id)
    if data.parent_id is not None:
        await _assert_parent_ok(session, parent_id=data.parent_id, self_id=dept.id)
        dept.parent_id = data.parent_id
    if data.name is not None:
        dept.name = data.name
    if data.sort_order is not None:
        dept.sort_order = data.sort_order
    if data.leader_id is not None:
        if data.leader_id != 0 and await session.get(User, data.leader_id) is None:
            raise BadRequestError("负责人不存在")
        dept.leader_id = None if data.leader_id == 0 else data.leader_id
    if data.status is not None:
        dept.status = data.status
    if data.remark is not None:
        dept.remark = data.remark
    await session.commit()
    await session.refresh(dept)
    return dept


async def delete_dept(session: AsyncSession, principal: Principal, dept_id: int) -> None:
    dept = await get_dept(session, principal, dept_id)
    children = await session.execute(
        select(func.count()).select_from(Department).where(Department.parent_id == dept.id)
    )
    if (children.scalar_one() or 0) > 0:
        raise ConflictError("该部门下还有子部门，不能删除")
    users = await session.execute(
        select(func.count()).select_from(User).where(User.dept_id == dept.id)
    )
    if (users.scalar_one() or 0) > 0:
        raise ConflictError("该部门下还有员工，不能删除")
    await session.delete(dept)
    await session.commit()


# ------------------------------------------------------------------ 角色


def role_to_out(role: Role) -> dict[str, object]:
    return {
        "id": role.id,
        "name": role.name,
        "code": role.code,
        "menu_codes": parse_code_list(role.menu_codes),
        "data_scope": role.data_scope,
        "is_builtin": role.is_builtin,
        "status": role.status,
        "remark": role.remark,
        "created_at": role.created_at,
    }


async def list_roles(session: AsyncSession, principal: Principal) -> list[Role]:
    # 角色是全局配置，不做行级过滤；准入由菜单码 + 超管判定控制
    result = await session.execute(select(Role).order_by(Role.id))
    return list(result.scalars().all())


async def get_role(session: AsyncSession, role_id: int) -> Role:
    role = await session.get(Role, role_id)
    if role is None:
        raise NotFoundError("角色不存在")
    return role


def _assert_menu_codes_valid(codes: list[str]) -> None:
    unknown = sorted(set(codes) - set(ALL_MENU_CODES))
    if unknown:
        raise BadRequestError(f"未知菜单码：{', '.join(unknown)}")


async def _assert_actor_can_grant(principal: Principal, role: Role) -> None:
    if principal.is_super:
        return
    missing = [c for c in parse_code_list(role.menu_codes) if not principal.has_any_menu((c,))]
    if missing:
        raise ForbiddenError(f"不能分配自己不具备的权限：{', '.join(missing)}")


async def create_role(
    session: AsyncSession, principal: Principal, data: RoleIn
) -> dict[str, object]:
    _assert_menu_codes_valid(data.menu_codes)
    exists = await session.execute(select(Role.id).where(Role.code == data.code))
    if exists.scalar_one_or_none() is not None:
        raise ConflictError(f"角色编码 {data.code} 已存在")
    if data.data_scope > principal.data_scope and not principal.is_super:
        raise ForbiddenError("不能创建数据范围超过自己的角色")
    role = Role(
        name=data.name,
        code=data.code,
        menu_codes=join_list(data.menu_codes),
        data_scope=data.data_scope,
        status=data.status,
        remark=data.remark,
        is_builtin=False,
    )
    session.add(role)
    await session.commit()
    await session.refresh(role)
    return role_to_out(role)


async def update_role(
    session: AsyncSession, principal: Principal, role_id: int, data: RoleUpdate
) -> dict[str, object]:
    role = await get_role(session, role_id)
    await _assert_actor_can_grant(principal, role)
    if data.menu_codes is not None:
        _assert_menu_codes_valid(data.menu_codes)
        role.menu_codes = join_list(data.menu_codes)
    if data.data_scope is not None:
        if data.data_scope > principal.data_scope and not principal.is_super:
            raise ForbiddenError("不能把数据范围调到超过自己")
        role.data_scope = data.data_scope
    if data.name is not None:
        role.name = data.name
    if data.status is not None:
        role.status = data.status
    if data.remark is not None:
        role.remark = data.remark
    await session.commit()
    await session.refresh(role)
    return role_to_out(role)


async def _role_referenced(session: AsyncSession, role_id: int) -> bool:
    """逗号串没有外键，只能查出来解析。

    P0 数据量小（种子 3 个账号），这样做是诚实的；若将来用户上万，
    应加 `sys_user_role` 中间表，而不是在这里写更花的 LIKE——`%1%` 会误中 11、21。
    """
    result = await session.execute(select(User.id, User.role_ids).where(User.role_ids != ""))
    for _user_id, role_ids in result.all():
        if role_id in parse_id_list(role_ids):
            return True
    return False


async def delete_role(session: AsyncSession, principal: Principal, role_id: int) -> None:
    role = await get_role(session, role_id)
    if role.is_builtin:
        raise ConflictError("内置角色不能删除")
    await _assert_actor_can_grant(principal, role)
    if await _role_referenced(session, role_id):
        raise ConflictError("还有员工在使用该角色，不能删除")
    await session.delete(role)
    await session.commit()


# ------------------------------------------------------------------ 员工


def user_to_out(user: User) -> dict[str, object]:
    return {
        "id": user.id,
        "username": user.username,
        "real_name": user.real_name,
        "dept_id": user.dept_id,
        "role_ids": parse_id_list(user.role_ids),
        "phone": user.phone,
        "email": user.email,
        "is_super": user.is_super,
        "is_partner": user.is_partner,
        "status": user.status,
        "last_login_at": user.last_login_at,
        "created_at": user.created_at,
    }


async def list_users(
    session: AsyncSession,
    principal: Principal,
    query: UserQuery,
    *,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[User], int]:
    stmt = select(User)
    stmt = apply_scope(stmt, principal, entity=User, owner_field="id", dept_field="dept_id")
    if query.keyword:
        like = f"%{query.keyword}%"
        stmt = stmt.where(User.username.like(like) | User.real_name.like(like))
    if query.dept_id is not None:
        stmt = stmt.where(User.dept_id == query.dept_id)
    if query.status is not None:
        stmt = stmt.where(User.status == query.status)

    # total 必须在分页前算，且基于同一套过滤条件（含数据范围），否则前端页码会飘
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    result = await session.execute(
        stmt.order_by(User.id).offset((page - 1) * page_size).limit(page_size)
    )
    return list(result.scalars().all()), int(total or 0)


async def get_user(session: AsyncSession, principal: Principal, user_id: int) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundError("员工不存在")
    if not ensure_visible(principal, dept_id=user.dept_id, owner_id=user.id):
        raise NotFoundError("员工不存在")
    return user


async def _load_roles(session: AsyncSession, role_ids: list[int]) -> list[Role]:
    if not role_ids:
        return []
    result = await session.execute(select(Role).where(Role.id.in_(role_ids)))
    roles = list(result.scalars().all())
    if len(roles) != len(set(role_ids)):
        missing = set(role_ids) - {r.id for r in roles}
        raise BadRequestError(f"角色不存在：{sorted(missing)}")
    return roles


async def _assert_roles_grantable(
    session: AsyncSession, principal: Principal, role_ids: list[int]
) -> None:
    for role in await _load_roles(session, role_ids):
        await _assert_actor_can_grant(principal, role)


async def create_user(session: AsyncSession, principal: Principal, data: UserIn) -> User:
    exists = await session.execute(select(User.id).where(User.username == data.username))
    if exists.scalar_one_or_none() is not None:
        raise ConflictError(f"用户名 {data.username} 已存在")
    if data.dept_id is not None and await session.get(Department, data.dept_id) is None:
        raise BadRequestError("部门不存在")
    await _assert_roles_grantable(session, principal, data.role_ids)

    user = User(
        username=data.username,
        password_hash=hash_password(data.password),
        real_name=data.real_name,
        dept_id=data.dept_id,
        role_ids=join_list(data.role_ids),
        phone=data.phone,
        email=data.email,
        is_partner=data.is_partner,
        status=data.status,
        remark=data.remark,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def _active_super_count(session: AsyncSession, *, exclude_id: int | None = None) -> int:
    stmt = (
        select(func.count())
        .select_from(User)
        .where(User.is_super.is_(True), User.status == STATUS_ENABLED)
    )
    if exclude_id is not None:
        stmt = stmt.where(User.id != exclude_id)
    return int((await session.execute(stmt)).scalar_one() or 0)


async def update_user(
    session: AsyncSession, principal: Principal, user_id: int, data: UserUpdate
) -> User:
    user = await get_user(session, principal, user_id)

    if data.dept_id is not None:
        if await session.get(Department, data.dept_id) is None:
            raise BadRequestError("部门不存在")
        user.dept_id = data.dept_id

    if data.role_ids is not None:
        await _assert_roles_grantable(session, principal, data.role_ids)
        user.role_ids = join_list(data.role_ids)

    if data.status is not None:
        if user.id == principal.user_id and data.status != STATUS_ENABLED:
            raise ForbiddenError("不能停用自己的账号")
        if user.is_super and data.status != STATUS_ENABLED:
            if await _active_super_count(session, exclude_id=user.id) == 0:
                raise ConflictError("至少保留一个启用状态的超级管理员")
        user.status = data.status
        if data.status != STATUS_ENABLED:
            # 禁用即刻踢掉已签发令牌，否则"禁用"要等令牌过期才生效
            user.token_version += 1

    if data.real_name is not None:
        user.real_name = data.real_name
    if data.phone is not None:
        user.phone = data.phone
    if data.email is not None:
        user.email = data.email
    if data.is_partner is not None:
        user.is_partner = data.is_partner
    if data.remark is not None:
        user.remark = data.remark

    await session.commit()
    await session.refresh(user)
    return user


async def reset_user_password(
    session: AsyncSession, principal: Principal, user_id: int, new_password: str
) -> None:
    user = await get_user(session, principal, user_id)
    if user.is_super and not principal.is_super:
        raise ForbiddenError("不能重置超级管理员的口令")
    user.password_hash = hash_password(new_password)
    user.token_version += 1
    await session.commit()


async def delete_user(session: AsyncSession, principal: Principal, user_id: int) -> None:
    user = await get_user(session, principal, user_id)
    if user.id == principal.user_id:
        raise ForbiddenError("不能删除自己的账号")
    if user.is_super and await _active_super_count(session, exclude_id=user.id) == 0:
        raise ConflictError("至少保留一个启用状态的超级管理员")
    await session.delete(user)
    await session.commit()
