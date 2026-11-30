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
from typing import Any, Final

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Index,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import EnterpriseScopedMixin, TimestampMixin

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


# ---------------------------------------------------------------- 4B 智能体搭建

# 两种形态：简易 = 一段指令 + 可勾的只读工具；高级 = 一条**固定链**
# （有序工具步骤，无分支、无条件、无环）。**不做 DAG、不做节点表**——参照的节点表
# 本身也不执行，抄过来只是一个能存不能跑的编辑器。
MODE_SIMPLE: Final = "simple"
MODE_ADVANCED: Final = "advanced"

MODES: Final[dict[str, str]] = {MODE_SIMPLE: "简易", MODE_ADVANCED: "高级"}

RECORD_RUNNING: Final = "running"
RECORD_SUCCESS: Final = "success"
RECORD_FAILED: Final = "failed"


class AgentConfig(Base, EnterpriseScopedMixin, TimestampMixin):
    """一份可试跑的智能体定义。

    `tools`（简易形态）与 `chain`（高级形态）都是 JSONB：
    - `tools`: `["query_stock", ...]` —— 勾了哪些只读工具
    - `chain`: `[{"tool": "query_stock", "args": {"below_safety": true}}, ...]`

    **工具名与策略仍然由服务端 registry 说了算**：这里存的只是名字，
    执行时走 `registry.invoke()`，未注册 / 无权限 / write 档照样被拒。
    所以库里被手改也不会变成"AI 直写业务表"。
    """

    __tablename__ = "agent_config"
    __table_args__ = (
        UniqueConstraint("enterprise_id", "code", name="uq_agent_config_ent_code"),
        CheckConstraint("mode IN ('simple', 'advanced')", name="mode_valid"),
        Index("ix_agent_config_ent_mode", "enterprise_id", "mode"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default=MODE_SIMPLE)
    # 给模型的那段话（system）。不存提示词模板引擎，就是一句话
    instruction: Mapped[str] = mapped_column(Text, nullable=False)
    tools: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    chain: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    enable: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    remark: Mapped[str | None] = mapped_column(String(255))
    created_by: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)


class AgentExecRecord(Base, EnterpriseScopedMixin):
    """一次试跑。与 `agent_exec_log` 的分工：

    - `agent_exec_log`：**定时任务**（`agent_task`）每次执行的日志，一次一行；
    - `agent_exec_record`：**搭建页**试跑一次的完整记录，`steps` 里带每一步的工具、
      参数、耗时与结果摘要——"这次为什么给出这个结论"能倒着查。

    两个概念不合并：任务的执行周期由 `last_run_at` 驱动，试跑没有周期；
    硬塞一张表会让"这是定时跑的"与"这是人点的"混在同一列里。
    """

    __tablename__ = "agent_exec_record"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'success', 'failed')", name="status_valid"),
        CheckConstraint("mode IN ('simple', 'advanced')", name="mode_valid"),
        Index("ix_agent_exec_record_config", "config_id"),
        Index("ix_agent_exec_record_ent_started", "enterprise_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    config_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # 冗余一份名字：配置改了名或删了，历史记录还得看得懂
    config_name: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    input_text: Mapped[str] = mapped_column(Text, nullable=False)
    # [{seq, tool, args, ok, cost_ms, summary, error}]
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    output: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=RECORD_RUNNING)
    provider: Mapped[str | None] = mapped_column(String(16))
    fallback_reason: Mapped[str | None] = mapped_column(String(64))
    cost_ms: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_by: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
