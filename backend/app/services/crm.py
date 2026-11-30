"""CRM 服务：客户、公海、跟进、日报。

三条规则集中在这里，不散到路由里：

1. **公海 = `is_public=true` 且无归属**。移入与认领都用单条 `UPDATE ... WHERE` 完成，
   影响行数就是结果——不先查后改，并发下不会"两个人都认领成功"。
2. **能放谁进公海**：非超管只能放自己的客户。放别人的客户等于替他做主，不做。
3. **跟进写客户身上的三个时间**：`contact_time` / `last_follow_time` / `next_follow_time`，
   公海回收就是拿这些时间算闲置天数。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, Select, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import BadRequestError, NotFoundError
from app.core.logging import get_logger
from app.core.principal import Principal
from app.core.scope import apply_scope, ensure_visible
from app.models.crm import CrmCustomer, CrmDailyReport, CrmFollow
from app.services.numbering import business_date

logger = get_logger(__name__)

# 后台回收的 advisory lock 键。多进程/多 worker 同时到点时只有一个能跑。
RECYCLE_LOCK_KEY = 8301


def _scope(statement: Select[Any], principal: Principal) -> Select[Any]:
    # 客户表的归属列叫 owner_user_id，不是默认的 owner_id
    return apply_scope(statement, principal, entity=CrmCustomer, owner_field="owner_user_id")


def _like(keyword: str) -> str:
    return f"%{keyword.strip()}%"


async def list_customers(
    session: AsyncSession,
    principal: Principal,
    *,
    keyword: str | None = None,
    grade: str | None = None,
    is_public: bool = False,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[CrmCustomer], int]:
    """客户分页。`is_public=True` 时走公海列表（公海不看数据范围，谁都能看到）。"""
    statement: Select[Any] = select(CrmCustomer).where(CrmCustomer.is_public.is_(is_public))
    if not is_public:
        statement = _scope(statement, principal)
    if keyword:
        pattern = _like(keyword)
        statement = statement.where(
            or_(
                CrmCustomer.customer_name.ilike(pattern),
                CrmCustomer.company_name.ilike(pattern),
                CrmCustomer.phone.ilike(pattern),
            )
        )
    if grade:
        statement = statement.where(CrmCustomer.grade == grade)

    total = (
        await session.execute(select(func.count()).select_from(statement.subquery()))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                statement.order_by(CrmCustomer.updated_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), int(total)


async def get_customer(
    session: AsyncSession, principal: Principal, customer_id: int, *, allow_public: bool = False
) -> CrmCustomer:
    customer = await session.get(CrmCustomer, customer_id)
    if customer is None:
        raise NotFoundError("客户不存在")
    if customer.is_public:
        # 公海客户谁都能看（不然没法认领），但不能跟进/编辑
        if allow_public:
            return customer
        raise BadRequestError("该客户在公海，请先认领")
    if not ensure_visible(principal, dept_id=customer.dept_id, owner_id=customer.owner_user_id):
        raise NotFoundError("客户不存在")
    return customer


async def create_customer(
    session: AsyncSession,
    principal: Principal,
    *,
    customer_name: str,
    company_name: str | None = None,
    phone: str | None = None,
    tags: str | None = None,
    grade: str = "C",
    remark: str | None = None,
) -> CrmCustomer:
    customer = CrmCustomer(
        customer_name=customer_name.strip(),
        company_name=company_name,
        phone=phone,
        tags=tags,
        grade=grade,
        remark=remark,
        owner_user_id=principal.user_id,
        dept_id=principal.dept_id,
        is_public=False,
        contact_time=datetime.now(UTC),
    )
    session.add(customer)
    await session.flush()
    return customer


async def update_customer(
    session: AsyncSession,
    principal: Principal,
    customer_id: int,
    **fields: Any,
) -> CrmCustomer:
    customer = await get_customer(session, principal, customer_id)
    for key, value in fields.items():
        if value is not None:
            setattr(customer, key, value)
    await session.flush()
    return customer


async def release_to_public(session: AsyncSession, principal: Principal, ids: list[int]) -> int:
    """移入公海。非超管只能放自己的客户。"""
    statement = update(CrmCustomer).where(
        CrmCustomer.id.in_(ids), CrmCustomer.is_public.is_(False)
    )
    if not principal.sees_all:
        statement = statement.where(CrmCustomer.owner_user_id == principal.user_id)
    result = await session.execute(
        statement.values(is_public=True, owner_user_id=None, dept_id=None)
    )
    return int(cast("CursorResult[Any]", result).rowcount or 0)


async def claim(session: AsyncSession, principal: Principal, ids: list[int]) -> tuple[int, int]:
    """认领公海客户，返回 `(抢到, 没抢到)`。

    `WHERE is_public` 是关键：两个人同时点，数据库只会让第一条 UPDATE 生效。
    """
    now = datetime.now(UTC)
    result = await session.execute(
        update(CrmCustomer)
        .where(CrmCustomer.id.in_(ids), CrmCustomer.is_public.is_(True))
        .values(
            is_public=False,
            owner_user_id=principal.user_id,
            dept_id=principal.dept_id,
            contact_time=now,
        )
        .returning(CrmCustomer.id)
    )
    claimed = len(result.all())
    return claimed, len(ids) - claimed


async def add_follow(
    session: AsyncSession,
    principal: Principal,
    customer_id: int,
    *,
    follow_type: str,
    content: str,
    next_follow_time: datetime | None = None,
) -> CrmFollow:
    customer = await get_customer(session, principal, customer_id)
    now = datetime.now(UTC)
    follow = CrmFollow(
        customer_id=customer.id,
        user_id=principal.user_id,
        follow_type=follow_type,
        content=content.strip(),
        next_follow_time=next_follow_time,
    )
    session.add(follow)
    # 客户身上的时间由服务器写，前端传什么都不听
    customer.last_follow_time = now
    customer.contact_time = now
    if next_follow_time is not None:
        customer.next_follow_time = next_follow_time
    await session.flush()
    return follow


async def list_follows(
    session: AsyncSession,
    principal: Principal,
    *,
    customer_id: int | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[CrmFollow], int]:
    statement: Select[Any] = select(CrmFollow).join(
        CrmCustomer, CrmCustomer.id == CrmFollow.customer_id
    )
    # 跟进记录的可见性跟客户一致，不单独开一套规则
    statement = apply_scope(
        statement, principal, entity=CrmCustomer, owner_field="owner_user_id"
    ).where(CrmCustomer.is_public.is_(False))
    if customer_id is not None:
        statement = statement.where(CrmFollow.customer_id == customer_id)

    total = (
        await session.execute(select(func.count()).select_from(statement.subquery()))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                statement.order_by(CrmFollow.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), int(total)


async def get_daily(
    session: AsyncSession, principal: Principal, report_date: Any = None
) -> CrmDailyReport | None:
    """取自己的日报；没有就是还没写，不算错误。"""
    target = report_date or business_date()
    return (
        await session.execute(
            select(CrmDailyReport).where(
                CrmDailyReport.user_id == principal.user_id,
                CrmDailyReport.report_date == target,
            )
        )
    ).scalar_one_or_none()


async def save_daily(
    session: AsyncSession,
    principal: Principal,
    *,
    report_date: Any = None,
    call_cnt: int = 0,
    wechat_add_cnt: int = 0,
    intention_cust_cnt: int = 0,
    visit_cnt: int = 0,
    experience: str | None = None,
    tomorrow_plan: str | None = None,
) -> CrmDailyReport:
    """一天一条，重复保存覆盖。只能写自己的日报。"""
    target = report_date or business_date()
    report = await get_daily(session, principal, target)
    if report is None:
        report = CrmDailyReport(user_id=principal.user_id, report_date=target)
        session.add(report)
    report.call_cnt = call_cnt
    report.wechat_add_cnt = wechat_add_cnt
    report.intention_cust_cnt = intention_cust_cnt
    report.visit_cnt = visit_cnt
    report.experience = experience
    report.tomorrow_plan = tomorrow_plan
    await session.flush()
    return report


def _idle_cutoff(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


async def recycle_idle_customers(session: AsyncSession, *, days: int | None = None) -> int:
    """把闲置太久的私海客户放回公海，返回条数。

    闲置起点取"最后一次动过的痕迹"：跟进时间 → 联系时间 → 建档时间，哪个有算哪个。
    拿 `pg_try_advisory_lock` 兜住多进程重复执行（plan §7 把它列为悲观档风险之一）。
    """
    settings = get_settings()
    span = settings.crm_public_recycle_days if days is None else days
    cutoff = _idle_cutoff(span)

    locked = (
        await session.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": RECYCLE_LOCK_KEY})
    ).scalar_one()
    if not locked:
        logger.info("公海回收已在别的进程里跑，本次跳过")
        return -1
    try:
        result = await session.execute(
            update(CrmCustomer)
            .where(
                CrmCustomer.is_public.is_(False),
                func.coalesce(
                    CrmCustomer.last_follow_time, CrmCustomer.contact_time, CrmCustomer.created_at
                )
                < cutoff,
            )
            .values(is_public=True, owner_user_id=None, dept_id=None)
        )
        count = int(cast("CursorResult[Any]", result).rowcount or 0)
        if count:
            logger.info("公海回收：%s 个客户闲置超过 %s 天", count, span)
        return count
    finally:
        await session.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": RECYCLE_LOCK_KEY})
