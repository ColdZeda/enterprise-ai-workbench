"""站内消息：**全项目唯一发消息的地方**。

业务代码不直接 `session.add(Notice(...))`，一律走 `send()`——
否则"谁发的、属于哪个业务"会散在十几个地方，铃铛的未读数迟早对不上。

`send()` 不 commit：消息总是跟着触发它的业务事务一起提交，
业务回滚了消息也不该留下（否则用户会收到一张不存在的工单通知）。
"""

from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notice import Notice


async def send(
    session: AsyncSession,
    *,
    receive_user_id: int | None,
    title: str,
    content: str,
    biz_type: str | None = None,
    biz_id: int | None = None,
    created_by: int = 0,
) -> Notice | None:
    """发一条消息。收件人为空时静默跳过（不是所有业务都有归属人）。"""
    if not receive_user_id:
        return None
    notice = Notice(
        receive_user_id=receive_user_id,
        title=title[:255],
        content=content,
        biz_type=biz_type,
        biz_id=biz_id,
        is_read=0,
        created_by=created_by,
    )
    session.add(notice)
    await session.flush()
    return notice


async def send_many(
    session: AsyncSession,
    *,
    receive_user_ids: list[int],
    title: str,
    content: str,
    biz_type: str | None = None,
    biz_id: int | None = None,
    created_by: int = 0,
) -> int:
    sent = 0
    for user_id in dict.fromkeys(receive_user_ids):
        if await send(
            session,
            receive_user_id=user_id,
            title=title,
            content=content,
            biz_type=biz_type,
            biz_id=biz_id,
            created_by=created_by,
        ):
            sent += 1
    return sent


async def list_notices(
    session: AsyncSession,
    user_id: int,
    *,
    is_read: int | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Notice], int]:
    statement = select(Notice).where(Notice.receive_user_id == user_id)
    if is_read is not None:
        statement = statement.where(Notice.is_read == is_read)
    total = (
        await session.execute(select(func.count()).select_from(statement.subquery()))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                statement.order_by(Notice.id.desc()).offset((page - 1) * page_size).limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), int(total)


async def unread_count(session: AsyncSession, user_id: int) -> int:
    return int(
        (
            await session.execute(
                select(func.count())
                .select_from(Notice)
                .where(Notice.receive_user_id == user_id, Notice.is_read == 0)
            )
        ).scalar_one()
    )


async def mark_read(session: AsyncSession, user_id: int, notice_id: int) -> bool:
    """只能读自己的消息：`receive_user_id` 进 WHERE，别人的 id 返回 False（不越权）。"""
    result = await session.execute(
        update(Notice)
        .where(Notice.id == notice_id, Notice.receive_user_id == user_id)
        .values(is_read=1)
    )
    assert isinstance(result, CursorResult)
    return bool(result.rowcount)


async def mark_all_read(session: AsyncSession, user_id: int) -> int:
    result = await session.execute(
        update(Notice)
        .where(Notice.receive_user_id == user_id, Notice.is_read == 0)
        .values(is_read=1)
    )
    assert isinstance(result, CursorResult)
    return int(result.rowcount or 0)
