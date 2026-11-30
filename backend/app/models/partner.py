"""合伙人四表：分权 / 分利规则 / 业绩台账 / 结算流水。

与参照项目最大的两处不同（判据见 `plan-changes.md` D-016）：

1. **分权是真生效的**。参照把 `menu_codes` / `data_scope` 存进库，鉴权从不读；
   我们让 `enable=1` 的配置在建立 `Principal` 时并入（见 `services/auth.py`），
   所以"给某人加一条合伙人配置 → 他立刻多出菜单"是能测出来的行为。
2. **分利幂等靠部分唯一索引**，不是"先查一次再插"。

分利基数用**订单金额**（`so_order.total_amount`），不是毛利：采购价会变、
不含人工与运费，算出来的"毛利"站不住。这是**简化口径，不是会计口径**。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Final

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import EnterpriseScopedMixin, TimestampMixin

# 合伙人类型
PARTNER_BUSINESS: Final = "business"
PARTNER_PRODUCTION: Final = "production"
PARTNER_RESOURCE: Final = "resource"
PARTNER_CAREER: Final = "career"

PARTNER_TYPE_LABELS: Final[dict[str, str]] = {
    PARTNER_BUSINESS: "业务合伙人",
    PARTNER_PRODUCTION: "生产合伙人",
    PARTNER_RESOURCE: "资源合伙人",
    PARTNER_CAREER: "事业合伙人",
}

# 结算模式
SETTLE_BY_ORDER: Final = "order"
SETTLE_BY_PERFORMANCE: Final = "performance"

SETTLE_TYPE_LABELS: Final[dict[str, str]] = {
    SETTLE_BY_ORDER: "按订单",
    SETTLE_BY_PERFORMANCE: "按业绩",
}

# 流水状态
FLOW_PENDING: Final = "pending"
FLOW_SETTLED: Final = "settled"
FLOW_CANCELLED: Final = "cancelled"

FLOW_LABELS: Final[dict[str, str]] = {
    FLOW_PENDING: "待结算",
    FLOW_SETTLED: "已结算",
    FLOW_CANCELLED: "已作废",
}


class PartnerConfig(Base, TimestampMixin, EnterpriseScopedMixin):
    """分权配置：一个员工一条。"""

    __tablename__ = "partner_config"
    __table_args__ = (
        UniqueConstraint("enterprise_id", "user_id", name="uq_partner_config_enterprise_user"),
        CheckConstraint("default_ratio >= 0 AND default_ratio <= 100", name="ratio_in_range"),
        CheckConstraint("data_scope IN (1, 2, 3)", name="data_scope_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sys_user.id", ondelete="CASCADE"), nullable=False
    )
    partner_type: Mapped[str] = mapped_column(String(32), nullable=False, default=PARTNER_BUSINESS)
    # 合伙人身份下的数据范围，与角色取 max（只放大不缩小）
    data_scope: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    # 额外授予的菜单码，逗号串（与 sys_role.menu_codes 同一套写法）
    menu_codes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    default_ratio: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0")
    )
    enable: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    remark: Mapped[str | None] = mapped_column(String(512))


class PartnerSettleRule(Base, TimestampMixin, EnterpriseScopedMixin):
    """分利规则：按 (合伙人, 结算模式) 唯一。"""

    __tablename__ = "partner_settle_rule"
    __table_args__ = (
        UniqueConstraint(
            "enterprise_id", "user_id", "settle_type", name="uq_partner_rule_enterprise_user_type"
        ),
        CheckConstraint("settle_type IN ('order', 'performance')", name="settle_type_valid"),
        CheckConstraint("ratio >= 0 AND ratio <= 100", name="ratio_in_range"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sys_user.id", ondelete="CASCADE"), nullable=False
    )
    settle_type: Mapped[str] = mapped_column(String(16), nullable=False)
    ratio: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0"))
    # {"min_amount": 1000}；为空表示无门槛。JSONB 而不是 TEXT：将来按条件查询还能用索引
    settle_condition: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    enable: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)


class PartnerPerformance(Base, EnterpriseScopedMixin):
    """业绩台账：人填的业绩归属，自动核算的入口之一。"""

    __tablename__ = "partner_performance"
    __table_args__ = (
        CheckConstraint("performance_amount > 0", name="amount_positive"),
        CheckConstraint("ratio >= 0 AND ratio <= 100", name="ratio_in_range"),
        Index("ix_partner_performance_ent_user", "enterprise_id", "user_id"),
        Index("ix_partner_performance_period", "period"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sys_user.id", ondelete="CASCADE"), nullable=False
    )
    order_id: Mapped[int | None] = mapped_column(BigInteger)
    order_no: Mapped[str | None] = mapped_column(String(32))
    performance_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    ratio: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0"))
    # 预估分成 = 业绩金额 × 比例，落库是为了"台账当时算的"不被后来的规则改动篡改
    estimate_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("0")
    )
    period: Mapped[str] = mapped_column(String(7), nullable=False)
    remark: Mapped[str | None] = mapped_column(String(512))
    created_by: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class PartnerSettleFlow(Base, EnterpriseScopedMixin):
    """结算流水：一笔订单 / 一条业绩台账最多一条流水。

    两个部分唯一索引就是幂等闸——并发下也不会双写。
    """

    __tablename__ = "partner_settle_flow"
    __table_args__ = (
        CheckConstraint("settle_type IN ('order', 'performance')", name="settle_type_valid"),
        CheckConstraint("status IN ('pending', 'settled', 'cancelled')", name="status_valid"),
        CheckConstraint("base_amount >= 0", name="base_not_negative"),
        CheckConstraint("settle_amount >= 0", name="settle_not_negative"),
        Index(
            "uq_partner_flow_order",
            "enterprise_id",
            "settle_type",
            "order_id",
            unique=True,
            postgresql_where=text("order_id IS NOT NULL"),
        ),
        Index(
            "uq_partner_flow_performance",
            "enterprise_id",
            "settle_type",
            "performance_id",
            unique=True,
            postgresql_where=text("performance_id IS NOT NULL"),
        ),
        Index("ix_partner_flow_ent_user", "enterprise_id", "user_id"),
        Index("ix_partner_flow_ent_status", "enterprise_id", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sys_user.id", ondelete="CASCADE"), nullable=False
    )
    settle_type: Mapped[str] = mapped_column(String(16), nullable=False)
    order_id: Mapped[int | None] = mapped_column(BigInteger)
    performance_id: Mapped[int | None] = mapped_column(BigInteger)
    base_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    ratio: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    settle_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=FLOW_PENDING)
    settle_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    remark: Mapped[str | None] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
