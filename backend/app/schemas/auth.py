"""DTO：账号与登录。

口令长度上限 72 **字节**（bcrypt 的硬限制）。这里用 `max_length` 卡字符数只是第一道，
真正的字节校验在 `security.hash_password` 里——中文口令一个字 3 字节，字符数会骗人。
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=72)


class ChangePasswordIn(BaseModel):
    old_password: str = Field(min_length=1, max_length=72)
    new_password: str = Field(min_length=8, max_length=72)


class UserProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    real_name: str
    dept_id: int | None
    is_super: bool
    # 个人中心要显示的联系方式（sys_user 里本来就有这两列）
    phone: str | None = None
    email: str | None = None
    # 角色名（登录 / /auth/me 时现查，给个人中心的「所属角色」用）
    role_names: list[str] = Field(default_factory=list)


class LoginOut(BaseModel):
    user: UserProfile
    menu_codes: list[str]
    data_scope: int
    csrf_token: str


class MeOut(BaseModel):
    user: UserProfile
    menu_codes: list[str]
    data_scope: int
