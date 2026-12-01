"""系统配置与操作日志。

两张表都是"给运维和审计看的"，不是业务单据，所以不挂在任何业务域下面。

**`sys_config` 放两类东西**：业务可调参数（阈值、门槛、文案），以及**模型接入的端点与密钥**
（期四补丁 D 反转了早先"密钥只能放 `.env`"的决定，理由见 `plan-changes.md` D-029）。
密钥类的行 `is_secret=true`、值以 Fernet 密文存库，**入口只有 `/settings/ai-secrets`**
（掩码回显、留空不改）；通用参数表把它们排除在外——密文不该出现在一个可编辑的输入框里。
配置项的 `value_type` 决定前端用什么控件、后端怎么校验——**不做"字符串猜类型"**，
猜错的后果是 `"false"` 变成真值这种事故。

**`sys_oper_log` 由中间件在响应之后写**（`core/middleware.py`），独立会话、独立提交：
写日志失败只记 warning，绝不影响业务响应。所以这张表**不能有外键**，
也不能参与任何业务事务——否则一个日志插入失败会把已经成功的业务拖回滚。
"""

from __future__ import annotations

from datetime import datetime
from typing import Final

from sqlalchemy import (
    BigInteger,
    Boolean,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime

from app.core.db import Base
from app.models.base import EnterpriseScopedMixin, TimestampMixin

# ---------------------------------------------------------------- 配置分组

GROUP_SYSTEM: Final = "system"
GROUP_PURCHASE: Final = "purchase"
GROUP_STOCK: Final = "stock"
GROUP_KB: Final = "kb"
GROUP_AI: Final = "ai"
GROUP_OTHER: Final = "other"

GROUP_LABELS: Final[dict[str, str]] = {
    GROUP_SYSTEM: "系统",
    GROUP_PURCHASE: "采购",
    GROUP_STOCK: "库存",
    GROUP_KB: "知识库",
    GROUP_AI: "模型接入",
    GROUP_OTHER: "其他",
}

# ---------------------------------------------------------------- 值类型

VALUE_STR: Final = "str"
VALUE_INT: Final = "int"
VALUE_BOOL: Final = "bool"
VALUE_DECIMAL: Final = "decimal"

VALUE_TYPES: Final[frozenset[str]] = frozenset({VALUE_STR, VALUE_INT, VALUE_BOOL, VALUE_DECIMAL})


class SysConfig(Base, EnterpriseScopedMixin, TimestampMixin):
    """一条可改参数。`config_key` 用 `域.名称`（如 `purchase.approval_threshold`）。

    键名带域名，是为了在页面上按 `group_code` 分组时不靠人工维护前缀表。
    """

    __tablename__ = "sys_config"
    __table_args__ = (
        UniqueConstraint("enterprise_id", "config_key", name="uq_sys_config_ent_key"),
        Index("ix_sys_config_ent_group", "enterprise_id", "group_code"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    config_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    config_value: Mapped[str] = mapped_column(Text, nullable=False)
    value_type: Mapped[str] = mapped_column(String(8), nullable=False, default=VALUE_STR)
    group_code: Mapped[str] = mapped_column(String(16), nullable=False, default=GROUP_OTHER)
    remark: Mapped[str | None] = mapped_column(String(255))
    # 密钥类配置：值以 Fernet 密文存库，接口**只回显尾 4 位**，留空提交 = 不覆盖（D-029）。
    # 这一列由期四补丁 D（模型密钥页）启用；迁移 0013 先建列，省一次迁移。
    is_secret: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # 0 = 种子/系统写入
    updated_by: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default=text("0")
    )


class OperLog(Base):
    """一条写操作。只记非 GET（访问日志已经有 GET 了，这里再来一份只是重复）。

    `detail` 是**业务自己写的一句话**（"审批门槛 5000 → 8000"），
    由接口用 `core/audit.set_detail()` 塞进 `scope["state"]`，中间件取出来落库——
    中间件不认识业务，也不该认识。
    """

    __tablename__ = "sys_oper_log"
    __table_args__ = (
        Index("ix_sys_oper_log_ent_created", "enterprise_id", "created_at"),
        Index("ix_sys_oper_log_ent_user", "enterprise_id", "user_id", "created_at"),
        Index("ix_sys_oper_log_ent_module", "enterprise_id", "module", "action"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    enterprise_id: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=1, server_default=text("1"), index=True
    )
    trace_id: Mapped[str | None] = mapped_column(String(32))
    # 0 = 未认证（登录失败、过期令牌也会留痕，所以不能设外键）
    user_id: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default=text("0")
    )
    username: Mapped[str] = mapped_column(
        String(32), nullable=False, default="", server_default=text("''")
    )
    module: Mapped[str] = mapped_column(
        String(32), nullable=False, default="", server_default=text("''")
    )
    action: Mapped[str] = mapped_column(
        String(32), nullable=False, default="", server_default=text("''")
    )
    method: Mapped[str] = mapped_column(String(8), nullable=False)
    path: Mapped[str] = mapped_column(String(255), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(32))
    target_id: Mapped[int | None] = mapped_column(BigInteger)
    detail: Mapped[str | None] = mapped_column(Text)
    ip: Mapped[str | None] = mapped_column(String(45))
    status_code: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    duration_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
