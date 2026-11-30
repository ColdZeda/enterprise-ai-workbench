"""智能体任务的定时循环。

和公海回收一样，一个 `asyncio.Task` 就够，不引 APScheduler：

    EAW_AGENT_TICK_MINUTES=0   关闭循环（测试与 CI；靠接口手工执行）
    EAW_AGENT_TICK_MINUTES=1   每分钟看一眼有没有到点的 daily 任务

判断"到点"用 `services/agent.due_tasks()`：`HH:MM` 命中且 `last_run_at` 不是今天。
只对齐到分钟、不补跑漏掉的——本项目的定时任务是"提醒"，不是"记账"，
晚跑一小时不影响正确性，补跑反而会发出过期的提醒。
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.logging import get_logger
from app.models.agent import AgentTask
from app.services.agent import due_tasks, run_task

logger = get_logger(__name__)

_task: asyncio.Task[None] | None = None


async def run_once() -> int:
    """跑一轮到点的任务，返回执行了几个。"""
    settings = get_settings()
    now = datetime.now(ZoneInfo(settings.business_timezone))
    async with session_scope() as session:
        due = await due_tasks(session, now)
        task_ids = [task.id for task in due]

    executed = 0
    for task_id in task_ids:
        # 每个任务一个独立会话：一个失败不影响下一个（run_task 内部会 rollback）
        async with session_scope() as session:
            task = await session.get(AgentTask, task_id)
            if task is None:  # pragma: no cover - 并发删除
                continue
            try:
                await run_task(session, task, trigger_source="daily")
                executed += 1
            except Exception:
                logger.exception("智能体任务 %s 定时执行失败", task_id)
    return executed


async def _loop(interval_seconds: int) -> None:
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            await run_once()
        except asyncio.CancelledError:
            raise
        except Exception:  # 后台任务不能因为一次异常就彻底停掉
            logger.exception("智能体定时循环失败，等下一轮")


def start() -> asyncio.Task[None] | None:
    minutes = get_settings().agent_tick_minutes
    if minutes <= 0:
        logger.info("智能体定时循环已关闭（EAW_AGENT_TICK_MINUTES=0）")
        return None
    global _task
    _task = asyncio.create_task(_loop(minutes * 60))
    logger.info("智能体定时循环已启动：每 %s 分钟看一眼", minutes)
    return _task


async def stop() -> None:
    global _task
    if _task is not None:
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
        _task = None
