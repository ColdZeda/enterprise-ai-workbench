"""组织与账号：企业、部门、角色、员工。

与参照项目的关系（plan §3.1）：`enterprise` / `sys_dept` / `sys_role` / `sys_user`
是按本项目口径重新设计的**对等实现**，不是照搬字段。

两个刻意的简化，都有代价，写在这里避免被当成"没想到"：

1. `sys_user.role_ids` 是逗号串（plan §3.4 保留），代价是要处理去空格、非法 ID、
   删除角色后的悬空引用。读取时统一走 `parse_id_list()`，不要各处自己 split。
2. 没有中间表 `sys_user_role`。多角色并集由服务层算，角色删除需要检查引用。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import (
    STATUS_ENABLED,
    EnterpriseScopedMixin,
    TimestampMixin,
)


class Enterprise(Base, TimestampMixin):
    """企业。单租户下只有一行，id 恒为 1。"""

    __tablename__ = "enterprise"
    __table_args__ = (CheckConstraint("status IN (0, 1)", name="status_valid"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    short_name: Mapped[str | None] = mapped_column(String(50))
    contact_name: Mapped[str | None] = mapped_column(String(50))
    contact_phone: Mapped[str | None] = mapped_column(String(30))
    address: Mapped[str | None] = mapped_column(String(255))
    remark: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("1"))


class Department(Base, TimestampMixin, EnterpriseScopedMixin):
    """部门。支持父子层级，但数据权限只认"本部门"，不递归子部门（P0 口径）。"""

    __tablename__ = "sys_dept"
    __table_args__ = (
        UniqueConstraint("enterprise_id", "code", name="uq_sys_dept_enterprise_id_code"),
        Index("ix_sys_dept_parent_id", "parent_id"),
        CheckConstraint("status IN (0, 1)", name="status_valid"),
        CheckConstraint("parent_id IS NULL OR parent_id <> id", name="not_self_parent"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    parent_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("sys_dept.id", ondelete="RESTRICT"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    # 负责人：不做外键，避免与 sys_user 互相引用形成建表顺序死结；由服务层校验
    leader_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text(str(STATUS_ENABLED))
    )
    remark: Mapped[str | None] = mapped_column(String(255))


class Role(Base, TimestampMixin, EnterpriseScopedMixin):
    """角色：菜单码 + 数据权限。

    `menu_codes` 用逗号串存菜单码（plan §3.4）。多个角色取并集；
    `is_super` 用户额外拥有全部菜单，不依赖 menu_codes 的内容。
    """

    __tablename__ = "sys_role"
    __table_args__ = (
        UniqueConstraint("enterprise_id", "code", name="uq_sys_role_enterprise_id_code"),
        CheckConstraint("data_scope IN (1, 2, 3)", name="data_scope_valid"),
        CheckConstraint("status IN (0, 1)", name="status_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    menu_codes: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    data_scope: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("1"))
    is_builtin: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    status: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text(str(STATUS_ENABLED))
    )
    remark: Mapped[str | None] = mapped_column(String(255))


class User(Base, TimestampMixin, EnterpriseScopedMixin):
    """员工账号。

    `token_version` 是会话撤销的开关：JWT 里带 `ver`，与库里的值不一致即失效。
    退出登录 / 改密 / 禁用都会 +1，因此**撤销粒度是"该用户全部设备"**，
    不是单设备。单设备撤销需要一张会话表，属范围级改动，未做（见 plan-changes D-004）。
    """

    __tablename__ = "sys_user"
    __table_args__ = (
        UniqueConstraint("enterprise_id", "username", name="uq_sys_user_enterprise_id_username"),
        Index("ix_sys_user_dept_id", "dept_id"),
        CheckConstraint("status IN (0, 1)", name="status_valid"),
        CheckConstraint("token_version >= 0", name="token_version_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    username: Mapped[str] = mapped_column(String(50), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(200), nullable=False)
    real_name: Mapped[str] = mapped_column(String(50), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(100))
    dept_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("sys_dept.id", ondelete="RESTRICT"),
    )
    role_ids: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    is_super: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    is_partner: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    status: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text(str(STATUS_ENABLED))
    )
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    remark: Mapped[str | None] = mapped_column(String(255))
