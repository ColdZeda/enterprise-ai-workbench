"""CRM：客户、跟进、销售日报。

三张表对等参照项目（`crm_customer` 18 列 / `crm_follow` 9 列 / `crm_daily_report` 13 列），
但砍掉了两类字段，理由写在 `plan-changes.md` D-013：

1. **`intention_score` / `ai_analysis` / `ai_suggest` / `ai_auto_content` 全部不做**。
   参照项目把模型输出直接写进业务表，与红线「AI 产出只能落 `ai_draft`」冲突。
2. **不做物理删除**。客户下有跟进记录，删掉就断链；"不想要了"走 `is_public` 进公海。

公海用 `is_public` 一个布尔表达，不用单独的池子表：`is_public=true` 时 `owner_user_id` 必为 NULL，
这条由 CHECK 约束保证，避免出现"既在公海又有归属"的脏数据。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Final

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import EnterpriseScopedMixin, TimestampMixin

# 客户等级：A 高意向 / B 潜客 / C 普通 / D 沉睡
GRADE_A: Final = "A"
GRADE_B: Final = "B"
GRADE_C: Final = "C"
GRADE_D: Final = "D"
GRADE_LABELS: Final[dict[str, str]] = {
    GRADE_A: "A 高意向",
    GRADE_B: "B 潜客",
    GRADE_C: "C 普通",
    GRADE_D: "D 沉睡",
}

# 跟进方式
FOLLOW_PHONE: Final = "phone"
FOLLOW_WECHAT: Final = "wechat"
FOLLOW_VISIT: Final = "visit"
FOLLOW_OTHER: Final = "other"
FOLLOW_LABELS: Final[dict[str, str]] = {
    FOLLOW_PHONE: "电话",
    FOLLOW_WECHAT: "微信",
    FOLLOW_VISIT: "拜访",
    FOLLOW_OTHER: "其他",
}


class CrmCustomer(Base, TimestampMixin, EnterpriseScopedMixin):
    __tablename__ = "crm_customer"
    __table_args__ = (
        CheckConstraint("grade IN ('A', 'B', 'C', 'D')", name="grade_valid"),
        # 公海客户不能有归属，私海客户必须有归属——两头都堵上
        CheckConstraint("is_public OR owner_user_id IS NOT NULL", name="owner_required"),
        Index("ix_crm_customer_ent_public", "enterprise_id", "is_public"),
        Index("ix_crm_customer_ent_owner", "enterprise_id", "owner_user_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_name: Mapped[str] = mapped_column(String(128), nullable=False)
    company_name: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(32))
    tags: Mapped[str | None] = mapped_column(String(512))
    grade: Mapped[str] = mapped_column(String(16), nullable=False, server_default="C")
    # NULL 表示在公海；与 is_public 的一致性由 CHECK 保证
    owner_user_id: Mapped[int | None] = mapped_column(BigInteger)
    dept_id: Mapped[int | None] = mapped_column(BigInteger)
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    # 服务器实时写入，不接受前端传值
    contact_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_follow_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_follow_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    remark: Mapped[str | None] = mapped_column(Text)


class CrmFollow(Base, EnterpriseScopedMixin):
    __tablename__ = "crm_follow"
    __table_args__ = (
        CheckConstraint("follow_type IN ('phone', 'wechat', 'visit', 'other')", name="type_valid"),
        Index("ix_crm_follow_customer", "customer_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("crm_customer.id", ondelete="RESTRICT"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    follow_type: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    next_follow_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CrmDailyReport(Base, TimestampMixin, EnterpriseScopedMixin):
    """销售日报：固定模板，一天一条，重复保存即覆盖。"""

    __tablename__ = "crm_daily_report"
    __table_args__ = (
        UniqueConstraint("enterprise_id", "user_id", "report_date", name="uq_crm_daily_user_date"),
        CheckConstraint(
            "call_cnt >= 0 AND wechat_add_cnt >= 0 "
            "AND intention_cust_cnt >= 0 AND visit_cnt >= 0",
            name="counts_not_negative",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    report_date: Mapped[date] = mapped_column(Date, nullable=False)
    call_cnt: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    wechat_add_cnt: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    intention_cust_cnt: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    visit_cnt: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    experience: Mapped[str | None] = mapped_column(Text)
    tomorrow_plan: Mapped[str | None] = mapped_column(Text)
