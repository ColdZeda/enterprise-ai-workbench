"""公海回收的后台循环。

没用 APScheduler：只要"隔一阵跑一次"的话，一个 `asyncio.Task` 就够，
少一个依赖也少一处和事件循环的耦合。真正的并发保护在 SQL 侧——
`recycle_idle_customers()` 里拿 `pg_try_advisory_lock`，多进程同时到点只会跑一次。
"""

from __future__ import annotations

import asyncio

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.logging import get_logger
from app.services.crm import recycle_idle_customers

logger = get_logger(__name__)

_task: asyncio.Task[None] | None = None


async def run_once() -> int:
    """跑一次回收，返回处理的客户数；-1 表示别的进程正在跑。"""
    async with session_scope() as session:
        return await recycle_idle_customers(session)


async def _loop(interval_seconds: int) -> None:
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            await run_once()
        except asyncio.CancelledError:
            raise
        except Exception:  # 后台任务不能因为一次异常就彻底停掉
            logger.exception("公海回收失败，等下一轮")


def start() -> asyncio.Task[None] | None:
    """按配置启动循环；`interval_minutes=0` 时不启动。"""
    global _task
    minutes = get_settings().crm_recycle_interval_minutes
    if minutes <= 0:
        logger.info("公海回收后台循环已关闭（EAW_CRM_RECYCLE_INTERVAL_MINUTES=0）")
        return None
    _task = asyncio.create_task(_loop(minutes * 60))
    logger.info("公海回收后台循环已启动：每 %s 分钟一次", minutes)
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
