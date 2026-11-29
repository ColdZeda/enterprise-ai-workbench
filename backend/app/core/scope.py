"""数据权限收口（plan §6.2）。

**每个列表、详情、写操作都必须过这里**，不允许裸 `select()` 直接上路由。
它只做一件事：往已有语句上追加 WHERE，不负责取数。

刻意没做的：全局 base repository 自动过滤。它难以可靠覆盖原生 SQL、复杂 join、
批量写入、后台任务和显式绕过——那会制造"以为安全"的假象（plan §3.5）。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, false
from sqlalchemy.orm import InstrumentedAttribute

from app.core.principal import Principal


def _col(entity: type[object], field: str) -> InstrumentedAttribute[Any]:
    attr = getattr(entity, field, None)
    if not isinstance(attr, InstrumentedAttribute):
        raise ValueError(f"{entity.__name__} 没有字段 {field}，数据权限无法收口")
    return attr


def apply_scope(
    stmt: Select[Any],
    principal: Principal,
    *,
    entity: type[object],
    owner_field: str = "owner_id",
    dept_field: str | None = "dept_id",
) -> Select[Any]:
    """按当前登录者的数据范围过滤 `stmt`。

    | data_scope | 语义 | 过滤条件 |
    |---|---|---|
    | 3 | 全企业 | 不加条件 |
    | 2 | 本部门 | `dept_field = principal.dept_id`（不递归子部门，P0 口径） |
    | 1 | 本人 | `owner_field = principal.user_id` |
    """
    if principal.sees_all:
        return stmt

    if principal.sees_dept:
        if dept_field is None:
            raise ValueError("data_scope=本部门，但调用方没有提供 dept_field")
        if principal.dept_id is None:
            # 没有部门的人看到 0 行，而不是"看到全部"
            return stmt.where(false())
        return stmt.where(_col(entity, dept_field) == principal.dept_id)

    # 本人口径（含未知取值的兜底：一律按最严处理）
    return stmt.where(_col(entity, owner_field) == principal.user_id)


def ensure_visible(
    principal: Principal,
    *,
    dept_id: int | None = None,
    owner_id: int | None = None,
) -> bool:
    """详情/写操作专用：判断单条记录是否在数据范围内。

    列表能靠 SQL 过滤，但详情与写操作必须单独判——**只过滤列表是典型的越权漏洞**。
    """
    if principal.sees_all:
        return True
    if principal.sees_dept:
        return principal.dept_id is not None and dept_id == principal.dept_id
    return owner_id == principal.user_id
