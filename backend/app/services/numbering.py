"""单号发号。

**禁用 `COUNT(*) + 1`**（plan §3.3）：并发下两张单会拿到同一个号，
唯一约束会把它变成"偶发 500"，而且删过单之后就永远撞号。

做法：PG `SEQUENCE` + `nextval()`。`nextval` 是原子的，不占事务锁，
也不会因为回滚而重号（宁可跳号，不可重号）。

**一个已知取舍**：计数器按**单据类型**全局递增，不按天重置。
所以会出现 `PR-20261129-0001` 之后是 `PR-20261130-0002`。
要做到"每天都从 0001 开始"需要一张号段表（`sys_serial`），那是新增表，
属范围级改动，未做 —— 记在 plan-changes D-005。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Final, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings

DocKind = Literal["pr", "receipt", "payment", "so", "wo"]

_SEQUENCES: Final[dict[str, tuple[str, str]]] = {
    # kind: (sequence 名, 单号前缀)
    "pr": ("seq_pr_request_no", "PR"),
    "receipt": ("seq_pr_receipt_no", "RC"),
    "payment": ("seq_fin_payment_no", "PM"),
    "so": ("seq_so_order_no", "SO"),
    "wo": ("seq_prod_work_order_no", "WO"),
}

# 允许 9999 号以后继续增长，只是位数会变长；不是错，只是不好看
_MIN_WIDTH: Final = 4


def business_date(now: datetime | None = None) -> date:
    """业务日按 Asia/Shanghai 算，不按 UTC（plan §3.3）。"""
    settings = get_settings()
    moment = now or datetime.now(ZoneInfo("UTC"))
    return moment.astimezone(ZoneInfo(settings.business_timezone)).date()


async def next_no(session: AsyncSession, kind: DocKind) -> str:
    sequence, prefix = _SEQUENCES[kind]
    # sequence 名来自上面的常量表，不接受外部输入，因此拼进 SQL 是安全的
    value = (await session.execute(text(f"SELECT nextval('{sequence}')"))).scalar_one()
    return f"{prefix}-{business_date():%Y%m%d}-{int(value):0{_MIN_WIDTH}d}"
