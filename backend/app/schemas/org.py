"""DTO：组织（部门 / 角色 / 员工）。

对外用 `list[str]` / `list[int]`，库里是逗号串——转换只在这里做一次，
别让逗号串漏到接口层，否则前端要处理"去空格、去空段"这些脏活。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.base import DATA_SCOPE_ALL, DATA_SCOPE_DEPT, DATA_SCOPE_SELF

DataScope = int
_VALID_SCOPES = {DATA_SCOPE_SELF, DATA_SCOPE_DEPT, DATA_SCOPE_ALL}


# ------------------------------------------------------------------ 部门


class DeptIn(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    code: str = Field(min_length=1, max_length=50, pattern=r"^[a-zA-Z0-9_\-]+$")
    parent_id: int | None = None
    sort_order: int = 0
    leader_id: int | None = None
    status: int = Field(default=1, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=255)


class DeptUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    parent_id: int | None = None
    sort_order: int | None = None
    leader_id: int | None = None
    status: int | None = Field(default=None, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=255)


class DeptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    code: str
    parent_id: int | None
    sort_order: int
    leader_id: int | None
    status: int
    remark: str | None
    created_at: datetime


# ------------------------------------------------------------------ 角色


class RoleIn(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    code: str = Field(min_length=1, max_length=50, pattern=r"^[a-z][a-z0-9_]*$")
    menu_codes: list[str] = Field(default_factory=list)
    data_scope: DataScope = Field(default=DATA_SCOPE_SELF)
    status: int = Field(default=1, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=255)


class RoleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    menu_codes: list[str] | None = None
    data_scope: DataScope | None = None
    status: int | None = Field(default=None, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=255)


class RoleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    code: str
    menu_codes: list[str]
    data_scope: int
    is_builtin: bool
    status: int
    remark: str | None
    created_at: datetime


# ------------------------------------------------------------------ 员工


class UserIn(BaseModel):
    username: str = Field(min_length=2, max_length=50, pattern=r"^[a-zA-Z0-9_.\-]+$")
    password: str = Field(min_length=8, max_length=72)
    real_name: str = Field(min_length=1, max_length=50)
    dept_id: int | None = None
    role_ids: list[int] = Field(default_factory=list)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=100)
    is_partner: bool = False
    status: int = Field(default=1, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=255)


class UserUpdate(BaseModel):
    real_name: str | None = Field(default=None, min_length=1, max_length=50)
    dept_id: int | None = None
    role_ids: list[int] | None = None
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=100)
    is_partner: bool | None = None
    status: int | None = Field(default=None, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=255)


class UserResetPasswordIn(BaseModel):
    new_password: str = Field(min_length=8, max_length=72)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    real_name: str
    dept_id: int | None
    role_ids: list[int]
    phone: str | None
    email: str | None
    is_super: bool
    is_partner: bool
    status: int
    last_login_at: datetime | None
    created_at: datetime


class UserQuery(BaseModel):
    keyword: str | None = Field(default=None, max_length=50)
    dept_id: int | None = None
    status: int | None = Field(default=None, ge=0, le=1)
