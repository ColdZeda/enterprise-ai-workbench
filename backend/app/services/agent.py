"""智能体任务：模板执行 + 执行日志。

**红线（`plan-changes.md` D-016.9）：判定全在规则里，模型只写文案。**

四个模板的查询与计数都在这里用规则算完，模型（`app/ai/gateway.py`）拿到的只是
算好的事实摘要，吐回一段人话。模型输出落 `agent_exec_log.output` 与 `sys_notice.content`，
**不进任何业务表**。

事务边界照 `services/assistant.py` 的写法（红线 §1.12：模型调用不进事务）：

    事务 A：跑规则（可能写 biz_risk） + 落一条 running 日志 → commit
    无事务：调模型
    事务 B：回写日志的 output / provider → 发站内消息 → commit

无 key 时网关降级返回 `None`，规则文案照发，`provider=rule` 记进日志——演示时不会因为
模型不可用而中断。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import gateway
from app.ai.scenes import Scene
from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.models.agent import (
    LOG_FAILED,
    LOG_RUNNING,
    LOG_SUCCESS,
    TPL_FOLLOW_REMIND,
    TPL_ORDER_STALE,
    TPL_RISK_SCAN,
    TPL_STOCK_DIGEST,
    AgentExecLog,
    AgentTask,
)
from app.models.notice import BIZ_AGENT, BIZ_RISK
from app.models.org import User
from app.models.risk import RISK_FOLLOW_IDLE, RISK_SO_STALE, RISK_STOCK_LOW, BizRisk
from app.services import notice as notice_service
from app.services import risk as risk_service

logger = get_logger(__name__)

# 个人提醒消息的收件人上限：一次跑出几百条私信等于没有消息
_MAX_PERSONAL = 20


@dataclass(slots=True)
class Plan:
    """模板跑完的**事实**部分。文案由规则给出，模型只在后面加一段摘要。"""

    facts: dict[str, Any]
    headline: str
    details: list[str] = field(default_factory=list)
    # (收件人, 标题, 正文)：必须是确定的事实，不掺模型文本
    personal: list[tuple[int, str, str]] = field(default_factory=list)


async def _admin_ids(session: AsyncSession) -> list[int]:
    """企业管理员 = 超管 或 数据范围全企业。收件人为空时至少发给超管。"""
    users = (await session.execute(select(User))).scalars().all()
    ids = [user.id for user in users if user.is_super]
    if ids:
        return ids
    # 没有超管时退回"第一个启用账号"，保证告警不丢（参照也是这么兜的）
    first = (await session.execute(select(User.id).order_by(User.id).limit(1))).scalar_one_or_none()
    return [first] if first else []


# ------------------------------------------------------------------ 四个模板


async def _plan_risk_scan(session: AsyncSession) -> Plan:
    result = await risk_service.sync(session)
    headline = (
        f"风险巡检完成：本轮扫到 {result['found']} 条风险，"
        f"新增 {result['created']} 条，已存在 {result['existing']} 条，"
        f"自动收口 {result['closed']} 条。"
    )
    open_rows = (
        (
            await session.execute(
                select(BizRisk).where(BizRisk.status == "open").order_by(BizRisk.id.desc()).limit(8)
            )
        )
        .scalars()
        .all()
    )
    details = [f"· [{row.level}] {row.title}" for row in open_rows]
    return Plan(facts=result, headline=headline, details=details)


async def _plan_stock_digest(session: AsyncSession) -> Plan:
    findings = await risk_service.collect(session)
    low = [item for item in findings if item.source == RISK_STOCK_LOW]
    headline = f"库存体检：{len(low)} 个物料低于安全线。"
    details = [f"· {item.biz_no} {item.title}" for item in low[:10]]
    return Plan(facts={"low_stock": len(low)}, headline=headline, details=details)


async def _plan_follow_reminder(session: AsyncSession) -> Plan:
    findings = [
        item for item in await risk_service.collect(session) if item.source == RISK_FOLLOW_IDLE
    ]
    headline = f"客户跟进提醒：{len(findings)} 个客户超过约定天数没跟进。"
    details = [f"· {item.title}" for item in findings[:10]]
    personal: list[tuple[int, str, str]] = []
    for finding in findings[:_MAX_PERSONAL]:
        if not finding.owner_user_id:
            continue
        personal.append(
            (finding.owner_user_id, "智能体提醒：客户跟进", f"{finding.title}\n{finding.detail}")
        )
    return Plan(
        facts={"idle_customers": len(findings)},
        headline=headline,
        details=details,
        personal=personal,
    )


async def _plan_order_stale(session: AsyncSession) -> Plan:
    findings = [
        item for item in await risk_service.collect(session) if item.source == RISK_SO_STALE
    ]
    headline = f"订单停滞提醒：{len(findings)} 张已确认订单超过约定天数未出库。"
    details = [f"· {item.biz_no} {item.title}" for item in findings[:10]]
    return Plan(facts={"stale_orders": len(findings)}, headline=headline, details=details)


_PLANNERS = {
    TPL_RISK_SCAN: _plan_risk_scan,
    TPL_STOCK_DIGEST: _plan_stock_digest,
    TPL_FOLLOW_REMIND: _plan_follow_reminder,
    TPL_ORDER_STALE: _plan_order_stale,
}


# ------------------------------------------------------------------ 执行


def _compose(plan: Plan) -> str:
    return "\n".join([plan.headline, *plan.details])


async def _digest(task: AgentTask, plan: Plan) -> gateway.ChatResult:
    """让模型把事实写成一段人话。**拿不到就是拿不到**，不编。"""
    fact_text = _compose(plan)
    return await gateway.chat(
        scene=Scene.AGENT_DIGEST,
        messages=[
            {
                "role": "system",
                "content": (
                    "你是企业 ERP 的值班助理。用户会给你一段由系统规则算好的事实清单。"
                    "请用 2–3 句中文给出结论与优先处理顺序。"
                    "**只能使用清单里出现的数字与名称，不要推测、不要编造**；"
                    "清单为空时直接说没有需要处理的。"
                ),
            },
            {"role": "user", "content": task.biz_prompt + "\n\n【事实清单】\n" + fact_text},
        ],
    )


async def run_task(
    session: AsyncSession,
    task: AgentTask,
    *,
    trigger_source: str,
) -> AgentExecLog:
    """执行一次任务。

    **入参的 `task` 可能是别的会话里取出来的游离对象**，所以第一件事是按 id 重新取一遍：
    直接给它赋值（比如 `last_run_at`）不会落库，`due_tasks` 当天就会重复触发。
    """
    task_id = task.id
    attached = await session.get(AgentTask, task_id)
    if attached is None:
        raise NotFoundError("任务不存在")

    planner = _PLANNERS.get(attached.template_key)
    if planner is None:
        raise NotFoundError(f"未知的智能体模板：{attached.template_key}")

    started = datetime.now(UTC)
    log = AgentExecLog(
        task_id=attached.id,
        status=LOG_RUNNING,
        trigger_source=trigger_source,
        started_at=started,
        cost_ms=0,
    )
    session.add(log)
    await session.flush()
    log_id = log.id

    try:
        # ---- 事务 A：规则 + running 日志 ----
        plan = await planner(session)
        admin_ids = await _admin_ids(session)
        attached.last_run_at = started
        await session.commit()

        # ---- 无事务：模型只写文案 ----
        result = await _digest(attached, plan)

        # ---- 事务 B：回写日志 + 发消息 ----
        fresh = await session.get(AgentExecLog, log_id)
        if fresh is None:  # pragma: no cover - 并发删除
            raise NotFoundError("执行日志已被删除")
        body = _compose(plan)
        if result.content:
            body = f"{body}\n\nAI 摘要：{result.content}"
        fresh.status = LOG_SUCCESS
        fresh.output = body
        fresh.provider = result.provider
        fresh.fallback_reason = result.fallback_reason
        fresh.cost_ms = result.cost_ms
        fresh.finished_at = datetime.now(UTC)

        for user_id, title, content in plan.personal:
            await notice_service.send(
                session,
                receive_user_id=user_id,
                title=title,
                content=content,
                biz_type=BIZ_AGENT,
                biz_id=attached.id,
            )
        # 管理员那份带 AI 摘要；个人提醒只给确定事实
        await notice_service.send_many(
            session,
            receive_user_ids=admin_ids,
            title=attached.agent_name,
            content=body,
            biz_type=BIZ_RISK if attached.template_key == TPL_RISK_SCAN else BIZ_AGENT,
            biz_id=attached.id,
        )
        await session.commit()
        return fresh
    except Exception as exc:
        await session.rollback()
        failed = await session.get(AgentExecLog, log_id)
        if failed is not None:
            failed.status = LOG_FAILED
            failed.error_msg = str(exc)[:2000]
            failed.finished_at = datetime.now(UTC)
            await session.commit()
        logger.exception("智能体任务 %s 执行失败", task_id)
        raise


async def list_tasks(
    session: AsyncSession, *, enable: int | None = None, page: int = 1, page_size: int = 20
) -> tuple[list[AgentTask], int]:
    statement = select(AgentTask)
    if enable is not None:
        statement = statement.where(AgentTask.enable == enable)
    total = (
        await session.execute(select(func.count()).select_from(statement.subquery()))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                statement.order_by(AgentTask.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), int(total)


async def list_logs(
    session: AsyncSession,
    *,
    task_id: int | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[AgentExecLog], int]:
    statement = select(AgentExecLog)
    if task_id is not None:
        statement = statement.where(AgentExecLog.task_id == task_id)
    if status:
        statement = statement.where(AgentExecLog.status == status)
    total = (
        await session.execute(select(func.count()).select_from(statement.subquery()))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                statement.order_by(AgentExecLog.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), int(total)


async def due_tasks(session: AsyncSession, now: datetime) -> list[AgentTask]:
    """今天到点还没跑过的 daily 任务。分钟对齐即可，不追求秒级。

    **`last_run_at` 存的是 UTC，`now` 是业务时区的本地时间**，比较前必须先换算——
    直接拿 `.date()` 比，东八区早上 8 点跑完之后 UTC 还是前一天，当天会被重复触发。
    这和经营日报那个"当天"的时区 bug 是同一类（`phase3.md` 第六段第 3 条）。
    """
    settings = get_settings()
    tz = ZoneInfo(settings.business_timezone)
    tasks = (
        (
            await session.execute(
                select(AgentTask).where(AgentTask.trigger_type == "daily", AgentTask.enable == 1)
            )
        )
        .scalars()
        .all()
    )
    due: list[AgentTask] = []
    for task in tasks:
        if task.daily_at is None:
            continue
        if (now.hour, now.minute) != (task.daily_at.hour, task.daily_at.minute):
            continue
        if task.last_run_at is not None:
            last = task.last_run_at
            last_local = (last if last.tzinfo else last.replace(tzinfo=UTC)).astimezone(tz)
            if last_local.date() == now.date():
                continue
        due.append(task)
    return due


__all__ = ["due_tasks", "list_logs", "list_tasks", "run_task"]
