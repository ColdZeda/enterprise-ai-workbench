"""知识库问答历史：只记本人的，只给本人看。

写入口只有 `record()` 一处，由 `/kb/ask` 在拿到答案之后调用（**它不 commit**：
跟着调用方一起提交，问完回滚了也不该留一条"问过"）。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.kb import KbChatHistory


async def record(
    session: AsyncSession,
    *,
    user_id: int,
    question: str,
    answer: str | None,
    rejected: bool,
    reason: str | None,
    threshold: float | None,
    hits: list[dict[str, Any]],
    provider: str | None,
    fallback_reason: str | None,
    cost_ms: int,
) -> KbChatHistory:
    row = KbChatHistory(
        user_id=user_id,
        question=question,
        answer=answer,
        rejected=rejected,
        reason=reason,
        threshold=threshold,
        hits=hits,
        hit_count=len(hits),
        provider=provider,
        fallback_reason=fallback_reason,
        cost_ms=cost_ms,
    )
    session.add(row)
    await session.flush()
    return row


async def list_mine(
    session: AsyncSession,
    user_id: int,
    *,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[KbChatHistory], int]:
    statement = select(KbChatHistory).where(KbChatHistory.user_id == user_id)
    total = int(
        (await session.execute(select(func.count()).select_from(statement.subquery()))).scalar_one()
    )
    rows = (
        (
            await session.execute(
                statement.order_by(KbChatHistory.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), total
