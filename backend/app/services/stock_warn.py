"""库存预警：扫描一次，把"现在谁低于线"写进台账。

规则只有一条：`md_item.safety_stock × sys_config.stock.warn_ratio`（系数来自配置表，
改完下一次扫描生效）。**没有第二张规则表**，也就没有"到底哪个阈值算数"的问题。

扫描是幂等的：
- 低于线且没有 open 行 → 开一条；
- 已经有 open 行 → 更新数量/阈值/等级与 `last_seen_at`；
- 回到线上 → 自动 `closed`，`closed_at` 留痕。

这条"自动开、自动关"与 `biz_risk` 的"要人点已处理"是两套状态机，
所以两张表不合并（分工写在 `models/inventory.py` 的 `StockWarn` docstring 里）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import STATUS_ENABLED
from app.models.inventory import (
    LEVEL_CRITICAL,
    LEVEL_WARN,
    WARN_CLOSED,
    WARN_OPEN,
    StockWarn,
)
from app.models.purchase import Item
from app.services import settings as config_service

# 系数默认 1.0：物料自己的安全库存就是阈值
DEFAULT_RATIO: Final = Decimal("1.0")


def _level(stock_num: Decimal, threshold: Decimal) -> str:
    """低于一半算"严重"。**这条线是拍出来的**，写在 docstring 里免得被当成业务规则：
    它只影响标签颜色与排序，不触发任何自动动作（自动下单那种事永远要人点）。"""
    if threshold > 0 and stock_num <= threshold / 2:
        return LEVEL_CRITICAL
    return LEVEL_WARN


async def scan(session: AsyncSession) -> dict[str, int]:
    ratio = await config_service.get_decimal(session, "stock.warn_ratio", default=DEFAULT_RATIO)
    now = datetime.now(UTC)

    items = (
        (await session.execute(select(Item).where(Item.status == STATUS_ENABLED))).scalars().all()
    )
    open_rows = {
        row.item_id: row
        for row in (
            (await session.execute(select(StockWarn).where(StockWarn.status == WARN_OPEN)))
            .scalars()
            .all()
        )
    }

    created = updated = 0
    low_ids: set[int] = set()
    for item in items:
        threshold = (Decimal(item.safety_stock) * ratio).quantize(Decimal("0.001"))
        if item.stock_num >= threshold:
            continue
        low_ids.add(item.id)
        gap = (threshold - Decimal(item.stock_num)).quantize(Decimal("0.001"))
        row = open_rows.get(item.id)
        if row is None:
            session.add(
                StockWarn(
                    item_id=item.id,
                    item_code=item.code,
                    item_name=item.name,
                    stock_num=item.stock_num,
                    safety_stock=item.safety_stock,
                    threshold=threshold,
                    gap_qty=gap,
                    level=_level(item.stock_num, threshold),
                    status=WARN_OPEN,
                    first_seen_at=now,
                    last_seen_at=now,
                )
            )
            created += 1
            continue
        row.item_code = item.code
        row.item_name = item.name
        row.stock_num = item.stock_num
        row.safety_stock = item.safety_stock
        row.threshold = threshold
        row.gap_qty = gap
        row.level = _level(item.stock_num, threshold)
        row.last_seen_at = now
        updated += 1

    closed = 0
    for item_id, row in open_rows.items():
        if item_id in low_ids:
            continue
        row.status = WARN_CLOSED
        row.closed_at = now
        closed += 1

    await session.commit()
    return {"created": created, "updated": updated, "closed": closed, "open": len(low_ids)}


async def list_warns(
    session: AsyncSession,
    *,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[StockWarn], int]:
    statement = select(StockWarn)
    if status:
        statement = statement.where(StockWarn.status == status)
    total = int(
        (await session.execute(select(func.count()).select_from(statement.subquery()))).scalar_one()
    )
    rows = (
        (
            await session.execute(
                # open 在前、缺口大的在前：先看"现在要补多少"，历史留痕往后排
                statement.order_by(StockWarn.status.asc(), StockWarn.gap_qty.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), total
