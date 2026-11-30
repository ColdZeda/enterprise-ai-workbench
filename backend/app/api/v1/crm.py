"""CRM 接口：客户 / 公海 / 跟进 / 日报。

菜单码分四个：`crm:customer` 客户管理、`crm:public` 公海认领、`crm:follow` 跟进、`crm:daily` 日报。
客户列表与详情被"客户管理"和"公海"两处共用，所以这两个码取或；
真正的行级可见性由 `app/services/crm.py` 里的数据范围收口。
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session
from app.core.deps import require_menu
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.core.scope import apply_scope
from app.jobs import crm_recycle
from app.models.crm import CrmCustomer
from app.schemas.common import PageResult
from app.schemas.crm import (
    ClaimResultOut,
    CustomerDetailOut,
    CustomerIn,
    CustomerOut,
    CustomerUpdateIn,
    DailyIn,
    DailyOut,
    FollowIn,
    FollowOut,
    IdsIn,
    RecycleResultOut,
    ReleaseResultOut,
)
from app.services import crm as service
from app.services.numbering import business_date

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
CustomerAccess = Annotated[Principal, Depends(require_menu(Menu.CRM_CUSTOMER, Menu.CRM_PUBLIC))]
PublicAccess = Annotated[Principal, Depends(require_menu(Menu.CRM_PUBLIC))]
FollowAccess = Annotated[Principal, Depends(require_menu(Menu.CRM_FOLLOW, Menu.CRM_CUSTOMER))]
DailyAccess = Annotated[Principal, Depends(require_menu(Menu.CRM_DAILY))]


@router.get("/customers", response_model=ApiEnvelope, summary="客户列表（is_public=true 为公海）")
async def list_customers(
    principal: CustomerAccess,
    session: SessionDep,
    keyword: Annotated[str | None, Query(max_length=64)] = None,
    grade: Annotated[str | None, Query(max_length=1)] = None,
    is_public: Annotated[bool, Query()] = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await service.list_customers(
        session,
        principal,
        keyword=keyword,
        grade=grade,
        is_public=is_public,
        page=page,
        page_size=page_size,
    )
    page_result = PageResult[CustomerOut](
        items=[CustomerOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    return ok(page_result.model_dump())


@router.post("/customers", response_model=ApiEnvelope, summary="新建客户")
async def create_customer(
    principal: CustomerAccess, session: SessionDep, payload: CustomerIn
) -> ApiEnvelope:
    customer = await service.create_customer(
        session,
        principal,
        customer_name=payload.customer_name,
        company_name=payload.company_name,
        phone=payload.phone,
        tags=payload.tags,
        grade=payload.grade,
        remark=payload.remark,
    )
    await session.commit()
    return ok(CustomerOut.model_validate(customer).model_dump())


@router.post("/customers/claim", response_model=ApiEnvelope, summary="认领公海客户")
async def claim_customers(
    principal: PublicAccess, session: SessionDep, payload: IdsIn
) -> ApiEnvelope:
    claimed, skipped = await service.claim(session, principal, payload.ids)
    await session.commit()
    return ok(ClaimResultOut(claimed=claimed, skipped=skipped).model_dump())


@router.post("/customers/{customer_id}/release", response_model=ApiEnvelope, summary="移入公海")
async def release_customer(
    principal: CustomerAccess, session: SessionDep, customer_id: int
) -> ApiEnvelope:
    released = await service.release_to_public(session, principal, [customer_id])
    await session.commit()
    return ok(ReleaseResultOut(released=released).model_dump())


@router.get("/customers/{customer_id}", response_model=ApiEnvelope, summary="客户详情（含跟进）")
async def customer_detail(
    principal: CustomerAccess, session: SessionDep, customer_id: int
) -> ApiEnvelope:
    customer = await service.get_customer(
        session, principal, customer_id, allow_public=principal.has_any_menu((Menu.CRM_PUBLIC,))
    )
    follows, _ = await service.list_follows(
        session, principal, customer_id=customer_id, page_size=50
    )
    detail = CustomerDetailOut.model_validate(customer).model_dump()
    detail["follows"] = [FollowOut.model_validate(row).model_dump() for row in follows]
    return ok(detail)


@router.put("/customers/{customer_id}", response_model=ApiEnvelope, summary="编辑客户")
async def update_customer(
    principal: CustomerAccess,
    session: SessionDep,
    customer_id: int,
    payload: CustomerUpdateIn,
) -> ApiEnvelope:
    customer = await service.update_customer(
        session, principal, customer_id, **payload.model_dump(exclude_unset=True)
    )
    await session.commit()
    return ok(CustomerOut.model_validate(customer).model_dump())


@router.post("/customers/{customer_id}/follows", response_model=ApiEnvelope, summary="新增跟进")
async def create_follow(
    principal: FollowAccess, session: SessionDep, customer_id: int, payload: FollowIn
) -> ApiEnvelope:
    follow = await service.add_follow(
        session,
        principal,
        customer_id,
        follow_type=payload.follow_type,
        content=payload.content,
        next_follow_time=payload.next_follow_time,
    )
    await session.commit()
    return ok(FollowOut.model_validate(follow).model_dump())


@router.get("/follows", response_model=ApiEnvelope, summary="跟进记录分页")
async def list_follows(
    principal: FollowAccess,
    session: SessionDep,
    customer_id: Annotated[int | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await service.list_follows(
        session, principal, customer_id=customer_id, page=page, page_size=page_size
    )
    page_result = PageResult[FollowOut](
        items=[FollowOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    return ok(page_result.model_dump())


@router.get("/daily", response_model=ApiEnvelope, summary="取自己的日报")
async def get_daily(
    principal: DailyAccess,
    session: SessionDep,
    report_date: Annotated[date | None, Query()] = None,
) -> ApiEnvelope:
    target = report_date or business_date()
    report = await service.get_daily(session, principal, target)
    data = DailyOut.model_validate(report).model_dump() if report else None
    return ok({"report_date": target.isoformat(), "report": data})


@router.put("/daily", response_model=ApiEnvelope, summary="保存日报（一天一条，覆盖）")
async def save_daily(
    principal: DailyAccess, session: SessionDep, payload: DailyIn
) -> ApiEnvelope:
    report = await service.save_daily(
        session,
        principal,
        report_date=payload.report_date,
        call_cnt=payload.call_cnt,
        wechat_add_cnt=payload.wechat_add_cnt,
        intention_cust_cnt=payload.intention_cust_cnt,
        visit_cnt=payload.visit_cnt,
        experience=payload.experience,
        tomorrow_plan=payload.tomorrow_plan,
    )
    await session.commit()
    return ok(DailyOut.model_validate(report).model_dump())


@router.post("/public/recycle", response_model=ApiEnvelope, summary="手工触发公海回收")
async def trigger_recycle(principal: PublicAccess) -> ApiEnvelope:
    """手工跑一次，和后台定时任务调的是同一个函数（内置 advisory lock）。"""
    principal.require_menu(Menu.CRM_PUBLIC)
    recycled = await crm_recycle.run_once()
    return ok(
        RecycleResultOut(
            recycled=recycled, days=get_settings().crm_public_recycle_days
        ).model_dump()
    )


@router.get("/stat", response_model=ApiEnvelope, summary="客户统计")
async def stat(principal: CustomerAccess, session: SessionDep) -> ApiEnvelope:
    """手头客户按等级分 + 公海总数，给工作台和客户页顶部用。"""
    mine_stmt = (
        select(CrmCustomer.grade, func.count())
        .where(CrmCustomer.is_public.is_(False))
        .group_by(CrmCustomer.grade)
    )
    mine_stmt = apply_scope(mine_stmt, principal, entity=CrmCustomer, owner_field="owner_user_id")
    by_grade = {str(row[0]): int(row[1]) for row in (await session.execute(mine_stmt)).all()}
    public_total = (
        await session.execute(
            select(func.count()).select_from(CrmCustomer).where(CrmCustomer.is_public.is_(True))
        )
    ).scalar_one()
    return ok({"mine": sum(by_grade.values()), "by_grade": by_grade, "public": int(public_total)})
