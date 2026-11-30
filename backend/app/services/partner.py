"""合伙人：分权 / 分利规则 / 业绩台账 / 结算流水。

**分利怎么算（简化口径，不是会计口径）**

    基数 = 订单金额（`so_order.total_amount`）或业绩台账金额
    金额 = round(基数 × 比例 / 100, 2)

不拿 `md_item.purchase_price` 估毛利：采购价会变、不含人工与运费，
算出来的"毛利"站不住脚。宁可说清口径窄，不给一个假精确的数（D-016.4）。

**两条触发口，都不静默跳过**（D-016.5）

- 销售订单**出库**后自动按订单核算（`services/sales.py` 调用 `settle_for_order`）
- **业绩台账**保存后自动按业绩核算

没规则 / 基数低于门槛 / 对象不是启用中的合伙人 → 不生成流水，但**返回跳过原因**，
页面上能看出"这条为什么没算"。参照项目是 `return` 了事。
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.core.ids import join_list, parse_code_list
from app.core.logging import get_logger
from app.core.principal import Principal
from app.models.notice import BIZ_PARTNER
from app.models.org import User
from app.models.partner import (
    FLOW_CANCELLED,
    FLOW_PENDING,
    FLOW_SETTLED,
    PARTNER_TYPE_LABELS,
    SETTLE_BY_ORDER,
    SETTLE_BY_PERFORMANCE,
    PartnerConfig,
    PartnerPerformance,
    PartnerSettleFlow,
    PartnerSettleRule,
)
from app.services import notice as notice_service
from app.services.numbering import business_date

logger = get_logger(__name__)

TWO_PLACES = Decimal("0.01")


def _money(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _percent(base: Decimal, ratio: Decimal) -> Decimal:
    return _money(base * ratio / Decimal("100"))


def _self_only(principal: Principal) -> bool:
    """合伙人数据只有"全部 / 本人"两种口径——分利是按人算的，部门中间档不适用。"""
    return not principal.sees_all


def _by_self(statement: Select[Any], principal: Principal, column: Any) -> Select[Any]:
    if _self_only(principal):
        return statement.where(column == principal.user_id)
    return statement


# ------------------------------------------------------------------ 分权


async def list_configs(session: AsyncSession, principal: Principal) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(PartnerConfig, User)
            .join(User, User.id == PartnerConfig.user_id)
            .order_by(PartnerConfig.id.desc())
        )
    ).all()
    return [
        {
            "id": config.id,
            "user_id": config.user_id,
            "real_name": user.real_name,
            "username": user.username,
            "partner_type": config.partner_type,
            "data_scope": config.data_scope,
            "menu_codes": parse_code_list(config.menu_codes),
            "default_ratio": config.default_ratio,
            "enable": config.enable,
            "remark": config.remark,
            "created_at": config.created_at,
        }
        for config, user in rows
    ]


async def save_config(
    session: AsyncSession,
    principal: Principal,
    *,
    user_id: int,
    partner_type: str,
    data_scope: int,
    menu_codes: list[str],
    default_ratio: Decimal,
    enable: int,
    remark: str | None = None,
) -> PartnerConfig:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundError("员工不存在")
    if partner_type not in PARTNER_TYPE_LABELS:
        raise BadRequestError(f"合伙人类型不合法：{partner_type}")
    if data_scope not in (1, 2, 3):
        raise BadRequestError("数据范围只能是 1 / 2 / 3")
    if default_ratio < 0 or default_ratio > 100:
        raise BadRequestError("默认分成比例应在 0–100 之间")
    for code in menu_codes:
        if not code.strip():
            raise BadRequestError("菜单码不能为空串")

    config = (
        await session.execute(
            select(PartnerConfig).where(PartnerConfig.user_id == user_id).with_for_update()
        )
    ).scalar_one_or_none()
    if config is None:
        config = PartnerConfig(user_id=user_id)
        session.add(config)

    config.partner_type = partner_type
    config.data_scope = data_scope
    config.menu_codes = join_list(menu_codes)
    config.default_ratio = default_ratio
    config.enable = 1 if enable else 0
    config.remark = remark
    # 两处身份口径必须同步，否则"是合伙人但没有配置"会让鉴权与展示打架
    user.is_partner = bool(config.enable)
    await session.flush()
    return config


# ------------------------------------------------------------------ 分利规则


async def list_rules(session: AsyncSession, principal: Principal) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(PartnerSettleRule, User)
            .join(User, User.id == PartnerSettleRule.user_id)
            .order_by(PartnerSettleRule.id.desc())
        )
    ).all()
    return [
        {
            "id": rule.id,
            "user_id": rule.user_id,
            "real_name": user.real_name,
            "settle_type": rule.settle_type,
            "ratio": rule.ratio,
            "settle_condition": rule.settle_condition,
            "min_amount": (rule.settle_condition or {}).get("min_amount"),
            "enable": rule.enable,
            "created_at": rule.created_at,
        }
        for rule, user in rows
    ]


async def save_rule(
    session: AsyncSession,
    principal: Principal,
    *,
    user_id: int,
    settle_type: str,
    ratio: Decimal,
    min_amount: Decimal | None,
    enable: int,
) -> PartnerSettleRule:
    if await session.get(User, user_id) is None:
        raise NotFoundError("员工不存在")
    if settle_type not in (SETTLE_BY_ORDER, SETTLE_BY_PERFORMANCE):
        raise BadRequestError("结算模式只能是 order / performance")
    if ratio < 0 or ratio > 100:
        raise BadRequestError("分成比例应在 0–100 之间")
    if min_amount is not None and min_amount < 0:
        raise BadRequestError("起算门槛不能为负")

    rule = (
        await session.execute(
            select(PartnerSettleRule).where(
                PartnerSettleRule.user_id == user_id,
                PartnerSettleRule.settle_type == settle_type,
            )
        )
    ).scalar_one_or_none()
    if rule is None:
        rule = PartnerSettleRule(user_id=user_id, settle_type=settle_type)
        session.add(rule)
    rule.ratio = ratio
    rule.settle_condition = {"min_amount": str(min_amount)} if min_amount is not None else None
    rule.enable = 1 if enable else 0
    await session.flush()
    return rule


# ------------------------------------------------------------------ 结算核算


async def _settle_once(
    session: AsyncSession,
    *,
    user_id: int,
    settle_type: str,
    base_amount: Decimal,
    order_id: int | None = None,
    performance_id: int | None = None,
    remark: str = "",
) -> tuple[PartnerSettleFlow | None, str | None]:
    """核算一笔分成。返回 (流水, 跳过原因)——两者必有其一。"""
    config = (
        await session.execute(select(PartnerConfig).where(PartnerConfig.user_id == user_id))
    ).scalar_one_or_none()
    if config is None or not config.enable:
        return None, "该销售不是启用中的合伙人，未核算分成"

    rule = (
        await session.execute(
            select(PartnerSettleRule).where(
                PartnerSettleRule.user_id == user_id,
                PartnerSettleRule.settle_type == settle_type,
                PartnerSettleRule.enable == 1,
            )
        )
    ).scalar_one_or_none()
    if rule is None:
        return None, f"没有配置「{settle_type}」的分利规则，未核算分成"

    threshold = (rule.settle_condition or {}).get("min_amount")
    if threshold is not None and base_amount < Decimal(str(threshold)):
        return None, f"基数 {base_amount} 低于门槛 {threshold}，未核算分成"

    if order_id is not None:
        id_clause = PartnerSettleFlow.order_id == order_id
    else:
        id_clause = PartnerSettleFlow.performance_id == performance_id
    existing = (
        await session.execute(
            select(PartnerSettleFlow).where(PartnerSettleFlow.settle_type == settle_type, id_clause)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing, None

    amount = _percent(base_amount, Decimal(rule.ratio))
    flow = PartnerSettleFlow(
        user_id=user_id,
        settle_type=settle_type,
        order_id=order_id,
        performance_id=performance_id,
        base_amount=_money(base_amount),
        ratio=rule.ratio,
        settle_amount=amount,
        status=FLOW_PENDING,
        remark=remark or None,
    )
    session.add(flow)
    try:
        await session.flush()
    except IntegrityError:
        # 并发下另一个事务已经写过了：部分唯一索引在这里拦住，按"已核算"处理
        await session.rollback()
        return None, "该笔已核算过（并发冲突），本次跳过"

    await notice_service.send(
        session,
        receive_user_id=user_id,
        title="分利待结算",
        content=(
            f"按 {Decimal(rule.ratio)}% 比例核算出一笔待结算分成 {amount}"
            f"（基数 {_money(base_amount)}）。到「合伙人 · 结算」确认。"
        ),
        biz_type=BIZ_PARTNER,
        biz_id=flow.id,
    )
    return flow, None


async def settle_for_order(
    session: AsyncSession,
    *,
    user_id: int,
    order_id: int,
    order_no: str,
    total_amount: Decimal,
) -> tuple[PartnerSettleFlow | None, str | None]:
    """订单出库后调用。出库与分利同事务：出库失败，分成也不会留下。"""
    return await _settle_once(
        session,
        user_id=user_id,
        settle_type=SETTLE_BY_ORDER,
        base_amount=total_amount,
        order_id=order_id,
        remark=f"订单 {order_no} 出库后自动核算",
    )


# ------------------------------------------------------------------ 业绩台账


async def list_performances(
    session: AsyncSession,
    principal: Principal,
    *,
    period: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[dict[str, Any]], int, dict[str, Any]]:
    statement = _by_self(select(PartnerPerformance), principal, PartnerPerformance.user_id)
    if period:
        statement = statement.where(PartnerPerformance.period == period)

    total = (
        await session.execute(select(func.count()).select_from(statement.subquery()))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                statement.order_by(PartnerPerformance.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    users = {
        user.id: user.real_name for user in (await session.execute(select(User))).scalars().all()
    }

    sum_stmt = select(
        func.coalesce(func.sum(PartnerPerformance.performance_amount), 0),
        func.coalesce(func.sum(PartnerPerformance.estimate_amount), 0),
    )
    sum_stmt = _by_self(sum_stmt, principal, PartnerPerformance.user_id)
    if period:
        sum_stmt = sum_stmt.where(PartnerPerformance.period == period)
    amount_sum, estimate_sum = (await session.execute(sum_stmt)).one()

    items = [
        {
            "id": row.id,
            "user_id": row.user_id,
            "real_name": users.get(row.user_id, ""),
            "order_id": row.order_id,
            "order_no": row.order_no,
            "performance_amount": row.performance_amount,
            "ratio": row.ratio,
            "estimate_amount": row.estimate_amount,
            "period": row.period,
            "remark": row.remark,
            "created_at": row.created_at,
        }
        for row in rows
    ]
    summary = {
        "performance_amount": _money(Decimal(str(amount_sum))),
        "estimate_amount": _money(Decimal(str(estimate_sum))),
        "note": "简化口径：基数 × 比例，不是会计口径",
    }
    return items, int(total), summary


async def create_performance(
    session: AsyncSession,
    principal: Principal,
    *,
    user_id: int,
    performance_amount: Decimal,
    order_id: int | None = None,
    period: str | None = None,
    remark: str | None = None,
) -> tuple[PartnerPerformance, str | None]:
    if await session.get(User, user_id) is None:
        raise NotFoundError("员工不存在")
    if performance_amount <= 0:
        raise BadRequestError("业绩金额必须大于 0")

    # 台账里的比例取**按业绩结算的规则**，没有规则才退回分权配置的默认比例。
    # 两处取不同的比例会出现"台账算 5%、流水算 10%"，对不上账。
    rule = (
        await session.execute(
            select(PartnerSettleRule).where(
                PartnerSettleRule.user_id == user_id,
                PartnerSettleRule.settle_type == SETTLE_BY_PERFORMANCE,
                PartnerSettleRule.enable == 1,
            )
        )
    ).scalar_one_or_none()
    if rule is not None:
        ratio = Decimal(rule.ratio)
    else:
        config = (
            await session.execute(select(PartnerConfig).where(PartnerConfig.user_id == user_id))
        ).scalar_one_or_none()
        ratio = Decimal(config.default_ratio) if config is not None else Decimal("0")

    record = PartnerPerformance(
        user_id=user_id,
        order_id=order_id,
        performance_amount=_money(performance_amount),
        ratio=ratio,
        estimate_amount=_percent(_money(performance_amount), ratio),
        period=period or f"{business_date():%Y-%m}",
        remark=remark,
        created_by=principal.user_id,
    )
    session.add(record)
    await session.flush()

    _, skip_reason = await _settle_once(
        session,
        user_id=user_id,
        settle_type=SETTLE_BY_PERFORMANCE,
        base_amount=_money(performance_amount),
        performance_id=record.id,
        remark="业绩台账自动核算",
    )
    return record, skip_reason


# ------------------------------------------------------------------ 结算流水


async def list_settles(
    session: AsyncSession,
    principal: Principal,
    *,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[dict[str, Any]], int, dict[str, Any]]:
    statement = _by_self(select(PartnerSettleFlow), principal, PartnerSettleFlow.user_id)
    if status:
        statement = statement.where(PartnerSettleFlow.status == status)

    total = (
        await session.execute(select(func.count()).select_from(statement.subquery()))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                statement.order_by(PartnerSettleFlow.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    users = {
        user.id: user.real_name for user in (await session.execute(select(User))).scalars().all()
    }

    sum_stmt = _by_self(
        select(
            func.count(),
            func.coalesce(func.sum(PartnerSettleFlow.settle_amount), 0),
        ).select_from(PartnerSettleFlow),
        principal,
        PartnerSettleFlow.user_id,
    )
    pending_stmt = _by_self(
        select(func.coalesce(func.sum(PartnerSettleFlow.settle_amount), 0)).where(
            PartnerSettleFlow.status == FLOW_PENDING
        ),
        principal,
        PartnerSettleFlow.user_id,
    )
    settled_stmt = _by_self(
        select(func.coalesce(func.sum(PartnerSettleFlow.settle_amount), 0)).where(
            PartnerSettleFlow.status == FLOW_SETTLED
        ),
        principal,
        PartnerSettleFlow.user_id,
    )
    count, amount_sum = (await session.execute(sum_stmt)).one()
    pending_sum = (await session.execute(pending_stmt)).scalar_one()
    settled_sum = (await session.execute(settled_stmt)).scalar_one()

    items = [
        {
            "id": row.id,
            "user_id": row.user_id,
            "real_name": users.get(row.user_id, ""),
            "settle_type": row.settle_type,
            "order_id": row.order_id,
            "performance_id": row.performance_id,
            "base_amount": row.base_amount,
            "ratio": row.ratio,
            "settle_amount": row.settle_amount,
            "status": row.status,
            "settle_at": row.settle_at,
            "remark": row.remark,
            "created_at": row.created_at,
        }
        for row in rows
    ]
    summary = {
        "count": int(count or 0),
        "settle_amount": _money(Decimal(str(amount_sum))),
        "pending_amount": _money(Decimal(str(pending_sum))),
        "settled_amount": _money(Decimal(str(settled_sum))),
    }
    return items, int(total), summary


async def _get_flow(session: AsyncSession, principal: Principal, flow_id: int) -> PartnerSettleFlow:
    flow = (
        await session.execute(
            select(PartnerSettleFlow).where(PartnerSettleFlow.id == flow_id).with_for_update()
        )
    ).scalar_one_or_none()
    if flow is None:
        raise NotFoundError("结算流水不存在")
    if _self_only(principal) and flow.user_id != principal.user_id:
        raise NotFoundError("结算流水不存在")
    return flow


async def mark_settled(
    session: AsyncSession, principal: Principal, flow_id: int, *, remark: str | None = None
) -> PartnerSettleFlow:
    flow = await _get_flow(session, principal, flow_id)
    if flow.status != FLOW_PENDING:
        raise ConflictError(f"流水当前是「{flow.status}」，只有待结算的能确认")
    flow.status = FLOW_SETTLED
    flow.settle_at = datetime.now(UTC)
    if remark:
        flow.remark = remark
    await session.flush()
    return flow


async def cancel_flow(
    session: AsyncSession, principal: Principal, flow_id: int, *, remark: str | None = None
) -> PartnerSettleFlow:
    flow = await _get_flow(session, principal, flow_id)
    if flow.status == FLOW_SETTLED:
        raise ConflictError("已结算的流水不能作废，只能走线下冲账")
    if flow.status == FLOW_CANCELLED:
        return flow
    flow.status = FLOW_CANCELLED
    if remark:
        flow.remark = remark
    await session.flush()
    return flow


__all__ = [
    "cancel_flow",
    "create_performance",
    "list_configs",
    "list_performances",
    "list_rules",
    "list_settles",
    "mark_settled",
    "save_config",
    "save_rule",
    "settle_for_order",
]
