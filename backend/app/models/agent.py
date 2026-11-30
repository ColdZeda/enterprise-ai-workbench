"""智能体任务与执行日志。

**这里没有 DAG，也没有节点表**（plan §1.4 明确不做）。一个任务 = 一个模板 + 一个定时，
模板的执行逻辑是四段真实查询，写在 `services/agent.py` 里。

红线（plan-changes D-016.9）：**判定全在规则里，模型只写文案**。
模型输出落 `agent_exec_log.output` 与 `sys_notice.content`，不进任何业务表。

定时不用 cron 表达式：`trigger_type = manual | daily` + `daily_at`，
后台循环每分钟看一眼"当前 HH:MM 命中且今天没跑过"。够演示、能测、零依赖。
"""

from __future__ import annotations

from datetime import datetime, time
from typing import Final

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Index,
    SmallInteger,
    String,
    Text,
    Time,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import EnterpriseScopedMixin

# 模板：执行逻辑在 services/agent.py 里按 key 分派
TPL_RISK_SCAN: Final = "risk_scan"
TPL_STOCK_DIGEST: Final = "stock_digest"
TPL_FOLLOW_REMIND: Final = "follow_reminder"
TPL_ORDER_STALE: Final = "order_stale"

TEMPLATES: Final[dict[str, dict[str, str]]] = {
    TPL_RISK_SCAN: {
        "name": "经营风险巡检",
        "desc": "扫库存 / 应付 / 订单 / 工单，把异常写进待办中心的风险区",
    },
    TPL_STOCK_DIGEST: {
        "name": "库存体检",
        "desc": "汇总低于安全线的物料，给补货建议",
    },
    TPL_FOLLOW_REMIND: {
        "name": "客户跟进提醒",
        "desc": "找出超过 N 天没跟进的客户，提醒对应销售",
    },
    TPL_ORDER_STALE: {
        "name": "订单停滞提醒",
        "desc": "确认超过 N 天仍未出库的订单，提醒仓管",
    },
}

TRIGGER_MANUAL: Final = "manual"
TRIGGER_DAILY: Final = "daily"

LOG_RUNNING: Final = "running"
LOG_SUCCESS: Final = "success"
LOG_FAILED: Final = "failed"


class AgentTask(Base, EnterpriseScopedMixin):
    __tablename__ = "agent_task"
    __table_args__ = (
        CheckConstraint("trigger_type IN ('manual', 'daily')", name="trigger_type_valid"),
        Index("ix_agent_task_ent_enable", "enterprise_id", "enable"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    agent_name: Mapped[str] = mapped_column(String(128), nullable=False)
    template_key: Mapped[str] = mapped_column(String(48), nullable=False)
    trigger_type: Mapped[str] = mapped_column(String(16), nullable=False, default=TRIGGER_MANUAL)
    # 只有 trigger_type=daily 时有意义
    daily_at: Mapped[time | None] = mapped_column(Time)
    biz_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    enable: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AgentExecLog(Base, EnterpriseScopedMixin):
    __tablename__ = "agent_exec_log"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'success', 'failed')", name="status_valid"),
        CheckConstraint("trigger_source IN ('manual', 'daily')", name="trigger_source_valid"),
        Index("ix_agent_exec_log_task", "task_id"),
        Index("ix_agent_exec_log_ent_started", "enterprise_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    task_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=LOG_RUNNING)
    trigger_source: Mapped[str] = mapped_column(String(16), nullable=False, default=TRIGGER_MANUAL)
    # 模型/规则生成的摘要（人话），不是给程序读的结构
    output: Mapped[str | None] = mapped_column(Text)
    error_msg: Mapped[str | None] = mapped_column(Text)
    # 沿用网关口径：real 走模型，rule 是降级
    provider: Mapped[str | None] = mapped_column(String(16))
    fallback_reason: Mapped[str | None] = mapped_column(String(64))
    cost_ms: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
