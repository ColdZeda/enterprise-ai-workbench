"""站内消息。

3C 只做**铃铛**：列表 / 未读数 / 已读。完整"消息中心"菜单页按 plan 附录 A 排在期四。

**发消息的地方只有一处**（`services/notice.py` 的 `send()`），
业务代码不直接 `session.add(Notice(...))`——否则"谁发的、发的什么类型"会散在各处。
"""

from __future__ import annotations

from datetime import datetime
from typing import Final

from sqlalchemy import BigInteger, Index, SmallInteger, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime

from app.core.db import Base
from app.models.base import EnterpriseScopedMixin

# 消息业务类型：前端据此跳转到对应页面
BIZ_PROD: Final = "prod_work_order"
BIZ_PARTNER: Final = "partner_settle"
BIZ_RISK: Final = "biz_risk"
BIZ_AGENT: Final = "agent_task"
BIZ_SO: Final = "so_order"

BIZ_LABELS: Final[dict[str, str]] = {
    BIZ_PROD: "生产工单",
    BIZ_PARTNER: "分利结算",
    BIZ_RISK: "风险预警",
    BIZ_AGENT: "智能体",
    BIZ_SO: "销售订单",
}


class Notice(Base, EnterpriseScopedMixin):
    __tablename__ = "sys_notice"
    __table_args__ = (
        Index("ix_sys_notice_ent_user_read", "enterprise_id", "receive_user_id", "is_read"),
        Index("ix_sys_notice_ent_biz", "enterprise_id", "biz_type", "biz_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    receive_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    biz_type: Mapped[str | None] = mapped_column(String(32))
    biz_id: Mapped[int | None] = mapped_column(BigInteger)
    is_read: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    # 0 = 系统发出
    created_by: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
