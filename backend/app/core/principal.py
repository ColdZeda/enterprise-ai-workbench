"""当前登录者（Principal）：权限判定的唯一入口。

不用 ORM 的 `User` 直接做权限判断，原因是数据范围来自**角色并集**，
每次判定都要先查角色表——那样很容易在某个分支忘了查就当成超管。
`Principal` 在鉴权依赖里一次性算好（菜单码集合 + 数据范围），后面全是纯内存判断。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.core.errors import ForbiddenError
from app.models.base import DATA_SCOPE_ALL, DATA_SCOPE_DEPT, DATA_SCOPE_SELF

# 超管不需要逐个授权；用一个不可能与真实菜单码冲突的通配符
WILDCARD: str = "*"


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: int
    username: str
    real_name: str
    dept_id: int | None
    is_super: bool
    data_scope: int
    menu_codes: frozenset[str] = field(default_factory=frozenset)
    token_version: int = 0

    def has_any_menu(self, codes: tuple[str, ...]) -> bool:
        if self.is_super or WILDCARD in self.menu_codes:
            return True
        return any(code in self.menu_codes for code in codes)

    def require_menu(self, *codes: str) -> None:
        """任一命中即可（等价参照项目的 `@RequireMenu` 多码取或）。"""
        if not self.has_any_menu(codes):
            raise ForbiddenError(f"缺少功能权限：{' / '.join(codes)}")

    def require_super(self) -> None:
        if not self.is_super:
            raise ForbiddenError("仅超级管理员可执行该操作")

    @property
    def sees_all(self) -> bool:
        return self.is_super or self.data_scope >= DATA_SCOPE_ALL

    @property
    def sees_dept(self) -> bool:
        return not self.sees_all and self.data_scope == DATA_SCOPE_DEPT

    @property
    def sees_self_only(self) -> bool:
        return not self.sees_all and self.data_scope == DATA_SCOPE_SELF
