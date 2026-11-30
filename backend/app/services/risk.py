"""风险扫描：**纯规则，不调模型**。

五个扫描器（`source`）：库存低于安全线 / 应付逾期 / 客户长期未跟进 /
订单确认后未出库 / 工单超期未完工。

两条设计约束（`plan-changes.md` D-016.7）：

1. **去重靠 fingerprint**：`source:biz_type:biz_id` 唯一。已经处置过的不再生成，
   否则每天新增一条同样的提醒，待办中心三天就废了。
2. **处置状态只有一套**，就在待办中心。合伙人页不再做"风险"tab——
   同一个风险有两个入口，必然出现一边标已处理、另一边还是红的。

扫描器不接收 `Principal`：它是系统行为，不是"某个人在看什么"。
列表与处置才走数据权限。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import BadRequestError, NotFoundError
from app.core.logging import get_logger
from app.core.principal import Principal
from app.models.crm import CrmCustomer
from app.models.finance import PAYABLE_PAID, PAYABLE_VOID, Payable
from app.models.prod import WO_CANCELLED, WO_DONE, WorkOrder
from app.models.purchase import Item
from app.models.risk import (
    LEVEL_LABELS,
    RISK_FOLLOW_IDLE,
    RISK_HIGH,
    RISK_MEDIUM,
    RISK_OPEN,
    RISK_PAYABLE_OVERDUE,
    RISK_SO_STALE,
    RISK_STOCK_LOW,
    RISK_WO_OVERDUE,
    SOURCE_LABELS,
    BizRisk,
)
from app.models.sales import ORDER_CONFIRMED, SalesOrder
from app.services.numbering import business_date

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Finding:
    """一条扫描结果。`fingerprint` 是去重键，不要手写字符串拼在调用处。"""

    source: str
    biz_type: str
    biz_id: int
    biz_no: str | None
    level: str
    title: str
    detail: str
    owner_user_id: int | None = None

    @property
    def fingerprint(self) -> str:
        return f"{self.source}:{self.biz_type}:{self.biz_id}"


def _money(value: Decimal | int | float | None) -> str:
    return f"{Decimal(str(value or 0)):.2f}"


# ------------------------------------------------------------------ 五个扫描器


async def _scan_stock(session: AsyncSession) -> list[Finding]:
    items = (
        (
            await session.execute(
                select(Item).where(Item.stock_num < Item.safety_stock).order_by(Item.id)
            )
        )
        .scalars()
        .all()
    )
    findings: list[Finding] = []
    for item in items:
        # 库存为 0 直接判高：那是断料，不是"偏低"
        level = RISK_HIGH if Decimal(item.stock_num) <= 0 else RISK_MEDIUM
        findings.append(
            Finding(
                source=RISK_STOCK_LOW,
                biz_type="md_item",
                biz_id=item.id,
                biz_no=item.code,
                level=level,
                title=f"《{item.name}》库存低于安全线",
                detail=(
                    f"物料 {item.code} 当前库存 {item.stock_num}，安全线 {item.safety_stock}，"
                    f"缺口 {Decimal(item.safety_stock) - Decimal(item.stock_num)}"
                ),
            )
        )
    return findings


async def _scan_payable(session: AsyncSession) -> list[Finding]:
    today = business_date()
    rows = (
        (
            await session.execute(
                select(Payable)
                .where(Payable.status.not_in((PAYABLE_PAID, PAYABLE_VOID)))
                .where(Payable.due_date < today)
                .order_by(Payable.due_date)
            )
        )
        .scalars()
        .all()
    )
    findings: list[Finding] = []
    for payable in rows:
        overdue_days = (today - payable.due_date).days
        unpaid = Decimal(payable.amount) - Decimal(payable.paid_amount)
        findings.append(
            Finding(
                source=RISK_PAYABLE_OVERDUE,
                biz_type="fin_payable",
                biz_id=payable.id,
                biz_no=f"#{payable.id}",
                level=RISK_HIGH if overdue_days > 7 else RISK_MEDIUM,
                title=f"应付 #{payable.id} 逾期 {overdue_days} 天",
                detail=(
                    f"应付金额 {_money(payable.amount)}，已付 {_money(payable.paid_amount)}，"
                    f"未付 {_money(unpaid)}，到期 {payable.due_date}"
                ),
            )
        )
    return findings


async def _scan_follow(session: AsyncSession) -> list[Finding]:
    settings = get_settings()
    cutoff = datetime.now(UTC) - timedelta(days=settings.crm_public_recycle_days)
    # 与公海回收同一个闲置口径：跟进时间 → 联系时间 → 建档时间
    idle_since = func.coalesce(
        CrmCustomer.last_follow_time, CrmCustomer.contact_time, CrmCustomer.created_at
    )
    rows = (
        (
            await session.execute(
                select(CrmCustomer)
                .where(CrmCustomer.is_public.is_(False), idle_since < cutoff)
                .order_by(CrmCustomer.id)
            )
        )
        .scalars()
        .all()
    )
    findings: list[Finding] = []
    for customer in rows:
        last = customer.last_follow_time or customer.contact_time or customer.created_at
        days = (datetime.now(UTC) - last).days
        name = customer.company_name or customer.customer_name
        findings.append(
            Finding(
                source=RISK_FOLLOW_IDLE,
                biz_type="crm_customer",
                biz_id=customer.id,
                biz_no=customer.customer_name,
                level=RISK_HIGH if customer.grade == "A" else RISK_MEDIUM,
                title=f"客户「{name}」已 {days} 天未跟进",
                detail=(
                    f"客户等级 {customer.grade}，最近跟进 "
                    f"{last:%Y-%m-%d}，超过 {settings.crm_public_recycle_days} 天，"
                    "到期会被公海回收"
                ),
                owner_user_id=customer.owner_user_id,
            )
        )
    return findings


async def _scan_order(session: AsyncSession) -> list[Finding]:
    settings = get_settings()
    cutoff = datetime.now(UTC) - timedelta(days=settings.risk_order_stale_days)
    rows = (
        (
            await session.execute(
                select(SalesOrder)
                .where(SalesOrder.status == ORDER_CONFIRMED, SalesOrder.created_at < cutoff)
                .order_by(SalesOrder.id)
            )
        )
        .scalars()
        .all()
    )
    return [
        Finding(
            source=RISK_SO_STALE,
            biz_type="so_order",
            biz_id=order.id,
            biz_no=order.no,
            level=RISK_MEDIUM,
            title=f"订单 {order.no} 确认后未出库",
            detail=(
                f"客户 {order.customer_name}，金额 {_money(order.total_amount)}，"
                f"创建于 {order.created_at:%Y-%m-%d}，"
                f"超过 {settings.risk_order_stale_days} 天未出库"
            ),
            owner_user_id=order.owner_user_id,
        )
        for order in rows
    ]


async def _scan_work_order(session: AsyncSession) -> list[Finding]:
    today = business_date()
    work_orders = (
        (
            await session.execute(
                select(WorkOrder)
                .where(WorkOrder.status.not_in((WO_DONE, WO_CANCELLED)))
                .where(WorkOrder.plan_finish_date.is_not(None), WorkOrder.plan_finish_date < today)
                .order_by(WorkOrder.id)
            )
        )
        .scalars()
        .all()
    )
    findings: list[Finding] = []
    for work_order in work_orders:
        if work_order.plan_finish_date is None:  # pragma: no cover - SQL 已过滤
            continue
        overdue_days = (today - work_order.plan_finish_date).days
        findings.append(
            Finding(
                source=RISK_WO_OVERDUE,
                biz_type="prod_work_order",
                biz_id=work_order.id,
                biz_no=work_order.no,
                level=RISK_HIGH if overdue_days > 3 else RISK_MEDIUM,
                title=f"工单 {work_order.no} 超期 {overdue_days} 天未完工",
                detail=(
                    f"物料《{work_order.item_name}》计划 {work_order.produce_num}，"
                    f"计划完工 {work_order.plan_finish_date}，当前状态 {work_order.status}"
                ),
                owner_user_id=work_order.owner_user_id,
            )
        )
    return findings


async def collect(session: AsyncSession) -> list[Finding]:
    findings: list[Finding] = []
    findings += await _scan_stock(session)
    findings += await _scan_payable(session)
    findings += await _scan_follow(session)
    findings += await _scan_order(session)
    findings += await _scan_work_order(session)
    return findings


async def sync(session: AsyncSession) -> dict[str, int]:
    """跑一次全量扫描并入库。返回 {扫描到的, 新增的, 已存在的, 已处置的}。"""
    findings = await collect(session)
    if not findings:
        return {"found": 0, "created": 0, "existing": 0, "closed": 0}

    existing = {
        risk.fingerprint: risk for risk in (await session.execute(select(BizRisk))).scalars().all()
    }
    created = 0
    kept = 0
    for finding in findings:
        current = existing.get(finding.fingerprint)
        if current is None:
            session.add(
                BizRisk(
                    source=finding.source,
                    biz_type=finding.biz_type,
                    biz_id=finding.biz_id,
                    biz_no=finding.biz_no,
                    level=finding.level,
                    title=finding.title,
                    detail=finding.detail,
                    owner_user_id=finding.owner_user_id,
                    status=RISK_OPEN,
                    fingerprint=finding.fingerprint,
                )
            )
            created += 1
            continue
        kept += 1
        # 已处置的不动：处置是人的决定，扫描器无权把它翻回未处置
        if current.status == RISK_OPEN:
            current.level = finding.level
            current.title = finding.title
            current.detail = finding.detail

    # 这一轮没再扫到的未处置风险 → 说明问题没了，自动收口
    seen = {finding.fingerprint for finding in findings}
    closed = 0
    for fingerprint, risk in existing.items():
        if risk.status == RISK_OPEN and fingerprint not in seen:
            risk.status = "handled"
            risk.handled_at = datetime.now(UTC)
            closed += 1

    await session.flush()
    return {"found": len(findings), "created": created, "existing": kept, "closed": closed}


# ------------------------------------------------------------------ 列表与处置


def _by_scope(statement: Select[Any], principal: Principal) -> Select[Any]:
    """风险只有"全部 / 看自己的 / 公共的"三种：部门口径对预警没有意义。"""
    if principal.sees_all:
        return statement
    return statement.where(
        (BizRisk.owner_user_id.is_(None)) | (BizRisk.owner_user_id == principal.user_id)
    )


async def list_risks(
    session: AsyncSession,
    principal: Principal,
    *,
    status: str | None = None,
    source: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[BizRisk], int]:
    statement = _by_scope(select(BizRisk), principal)
    if status:
        statement = statement.where(BizRisk.status == status)
    if source:
        statement = statement.where(BizRisk.source == source)
    total = (
        await session.execute(select(func.count()).select_from(statement.subquery()))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                statement.order_by(BizRisk.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), int(total)


async def open_count(session: AsyncSession, principal: Principal) -> int:
    return int(
        (
            await session.execute(
                select(func.count()).select_from(
                    _by_scope(select(BizRisk), principal)
                    .where(BizRisk.status == RISK_OPEN)
                    .subquery()
                )
            )
        ).scalar_one()
    )


async def handle(
    session: AsyncSession, principal: Principal, risk_id: int, *, status: str
) -> BizRisk:
    if status not in (RISK_OPEN, "handled", "ignored"):
        raise BadRequestError("处置状态不合法")
    risk = (
        await session.execute(select(BizRisk).where(BizRisk.id == risk_id).with_for_update())
    ).scalar_one_or_none()
    if risk is None:
        raise NotFoundError("风险记录不存在")
    if not principal.sees_all and risk.owner_user_id not in (None, principal.user_id):
        raise NotFoundError("风险记录不存在")
    risk.status = status
    risk.handled_by = principal.user_id
    risk.handled_at = datetime.now(UTC) if status != RISK_OPEN else None
    await session.flush()
    return risk


def labels() -> dict[str, dict[str, str]]:
    """给前端一份稳定的文案表，避免两边各写一套中文（§6 #1 的教训）。"""
    return {"source": dict(SOURCE_LABELS), "level": dict(LEVEL_LABELS)}
