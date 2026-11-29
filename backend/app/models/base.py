"""模型公共部分：时间戳与租户字段。

约定：
- 时间一律 `TIMESTAMPTZ`，DB 里存 UTC；业务日换算在应用层（plan §3.3）。
- `enterprise_id` 是**单租户演示字段**，值恒为 1；不建组合外键（plan §3.5）。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, func, text
from sqlalchemy.orm import Mapped, mapped_column


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class EnterpriseScopedMixin:
    enterprise_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        default=1,
        server_default=text("1"),
        index=True,
    )


# 状态：1 启用 / 0 停用。用 smallint 而不是 bool，将来要加"锁定""待审"不用改表。
STATUS_ENABLED = 1
STATUS_DISABLED = 0

# 数据权限：1 本人 / 2 本部门 / 3 全企业（plan §6.1）
DATA_SCOPE_SELF = 1
DATA_SCOPE_DEPT = 2
DATA_SCOPE_ALL = 3
