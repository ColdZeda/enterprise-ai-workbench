"""合伙人接口：分权 / 分利规则 / 业绩台账 / 结算流水（4 个 tab 各一个菜单码）。

**风险不在这里**（plan 附录 A）：风险预警只有待办中心一个权威入口，
合伙人页不做第五个 tab，免得同一个风险有两套处置状态。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import require_menu
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.schemas.common import PageResult
from app.schemas.partner import (
    ConfigIn,
    ConfigOut,
    PerformanceIn,
    PerformanceOut,
    RuleIn,
    RuleOut,
    SettleOut,
)
from app.services import partner as service

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
ConfigAccess = Annotated[Principal, Depends(require_menu(Menu.PARTNER_CONFIG))]
RuleAccess = Annotated[Principal, Depends(require_menu(Menu.PARTNER_RULE))]
PerformanceAccess = Annotated[Principal, Depends(require_menu(Menu.PARTNER_PERFORMANCE))]
SettleAccess = Annotated[Principal, Depends(require_menu(Menu.PARTNER_SETTLE))]


@router.get("/configs", response_model=ApiEnvelope, summary="分权配置列表")
async def list_configs(principal: ConfigAccess, session: SessionDep) -> ApiEnvelope:
    rows = await service.list_configs(session, principal)
    return ok([ConfigOut.model_validate(row).model_dump() for row in rows])


@router.post("/configs", response_model=ApiEnvelope, summary="保存分权配置")
async def save_config(
    principal: ConfigAccess, session: SessionDep, payload: ConfigIn
) -> ApiEnvelope:
    config = await service.save_config(
        session,
        principal,
        user_id=payload.user_id,
        partner_type=payload.partner_type,
        data_scope=payload.data_scope,
        menu_codes=payload.menu_codes,
        default_ratio=payload.default_ratio,
        enable=payload.enable,
        remark=payload.remark,
    )
    await session.commit()
    rows = await service.list_configs(session, principal)
    saved = next((row for row in rows if row["id"] == config.id), None)
    return ok(ConfigOut.model_validate(saved).model_dump() if saved else None)


@router.get("/rules", response_model=ApiEnvelope, summary="分利规则列表")
async def list_rules(principal: RuleAccess, session: SessionDep) -> ApiEnvelope:
    rows = await service.list_rules(session, principal)
    return ok([RuleOut.model_validate(row).model_dump() for row in rows])


@router.post("/rules", response_model=ApiEnvelope, summary="保存分利规则")
async def save_rule(principal: RuleAccess, session: SessionDep, payload: RuleIn) -> ApiEnvelope:
    rule = await service.save_rule(
        session,
        principal,
        user_id=payload.user_id,
        settle_type=payload.settle_type,
        ratio=payload.ratio,
        min_amount=payload.min_amount,
        enable=payload.enable,
    )
    await session.commit()
    rows = await service.list_rules(session, principal)
    saved = next((row for row in rows if row["id"] == rule.id), None)
    return ok(RuleOut.model_validate(saved).model_dump() if saved else None)


@router.get("/performances", response_model=ApiEnvelope, summary="业绩台账")
async def list_performances(
    principal: PerformanceAccess,
    session: SessionDep,
    period: Annotated[str | None, Query(max_length=7)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total, summary = await service.list_performances(
        session, principal, period=period, page=page, page_size=page_size
    )
    data = PageResult[PerformanceOut](
        items=[PerformanceOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    ).model_dump()
    data["summary"] = summary
    return ok(data)


@router.post("/performances", response_model=ApiEnvelope, summary="登记业绩")
async def create_performance(
    principal: PerformanceAccess, session: SessionDep, payload: PerformanceIn
) -> ApiEnvelope:
    record, skip_reason = await service.create_performance(
        session,
        principal,
        user_id=payload.user_id,
        performance_amount=payload.performance_amount,
        order_id=payload.order_id,
        period=payload.period,
        remark=payload.remark,
    )
    await session.commit()
    data = PerformanceOut.model_validate(
        {
            "id": record.id,
            "user_id": record.user_id,
            "real_name": "",
            "order_id": record.order_id,
            "order_no": record.order_no,
            "performance_amount": record.performance_amount,
            "ratio": record.ratio,
            "estimate_amount": record.estimate_amount,
            "period": record.period,
            "remark": record.remark,
            "created_at": record.created_at,
        }
    ).model_dump()
    # 没算成也要把原因带回去：前端能说清"为什么这条没产生结算"
    data["settle_skip_reason"] = skip_reason
    return ok(data)


@router.get("/settles", response_model=ApiEnvelope, summary="结算流水")
async def list_settles(
    principal: SettleAccess,
    session: SessionDep,
    status: Annotated[str | None, Query(max_length=16)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total, summary = await service.list_settles(
        session, principal, status=status, page=page, page_size=page_size
    )
    data = PageResult[SettleOut](
        items=[SettleOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    ).model_dump()
    data["summary"] = summary
    return ok(data)


@router.post("/settles/{flow_id}/settle", response_model=ApiEnvelope, summary="确认结算")
async def mark_settled(
    principal: SettleAccess,
    session: SessionDep,
    flow_id: int,
    remark: Annotated[str | None, Query(max_length=500)] = None,
) -> ApiEnvelope:
    flow = await service.mark_settled(session, principal, flow_id, remark=remark)
    await session.commit()
    rows, _, _ = await service.list_settles(session, principal, page=1, page_size=100)
    saved = next((row for row in rows if row["id"] == flow.id), None)
    return ok(SettleOut.model_validate(saved).model_dump() if saved else None)


@router.post("/settles/{flow_id}/cancel", response_model=ApiEnvelope, summary="作废流水")
async def cancel_flow(
    principal: SettleAccess,
    session: SessionDep,
    flow_id: int,
    remark: Annotated[str | None, Query(max_length=500)] = None,
) -> ApiEnvelope:
    flow = await service.cancel_flow(session, principal, flow_id, remark=remark)
    await session.commit()
    rows, _, _ = await service.list_settles(session, principal, page=1, page_size=100)
    saved = next((row for row in rows if row["id"] == flow.id), None)
    return ok(SettleOut.model_validate(saved).model_dump() if saved else None)
