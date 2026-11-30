"""设置页接口：参数配置（可改）+ 模型与环境（只读）+ 操作日志（只读）+ 横幅。

**两个菜单码分开**：`system:config` 管"能看到参数配置并改"，`system:log` 管操作日志。
合成一个码的后果是二选一的坏事——要么谁都看不到日志，要么"能改配置"顺手把全公司
的操作记录也放开了。

`/banner` 故意不要菜单码：工作台人人能进，横幅只是一句文案，卡权限只会让文案空着。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import get_settings
from app.core.db import get_session
from app.core.deps import PrincipalDep, require_menu
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.schemas.common import PageResult
from app.schemas.settings import (
    ConfigBatchIn,
    ConfigOut,
    OperLogOut,
    RuntimeOut,
)
from app.services import settings as service

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
ConfigAccess = Annotated[Principal, Depends(require_menu(Menu.SYSTEM_CONFIG))]
LogAccess = Annotated[Principal, Depends(require_menu(Menu.SYSTEM_LOG))]


@router.get("/configs", response_model=ApiEnvelope, summary="参数配置列表")
async def list_configs(
    principal: ConfigAccess,
    session: SessionDep,
    group_code: Annotated[str | None, Query(max_length=16)] = None,
) -> ApiEnvelope:
    rows = await service.list_configs(session, group_code=group_code)
    return ok([ConfigOut.model_validate(row).model_dump() for row in rows])


@router.put("/configs", response_model=ApiEnvelope, summary="批量改参数配置")
async def update_configs(
    request: Request,
    principal: ConfigAccess,
    session: SessionDep,
    payload: ConfigBatchIn,
) -> ApiEnvelope:
    changes = await service.update_configs(
        session, items=payload.items, updated_by=principal.user_id
    )
    await session.commit()
    audit.set_detail(
        request,
        "；".join(changes) if changes else "提交了配置但没有任何值变化",
        module="settings",
        action="update_config",
        target_type="sys_config",
    )
    return ok({"changed": len(changes), "changes": changes})


@router.get("/runtime", response_model=ApiEnvelope, summary="模型与环境（只读回显）")
async def runtime(principal: ConfigAccess) -> ApiEnvelope:
    conf = get_settings()
    return ok(
        RuntimeOut(
            app_name=conf.app_name,
            app_env=conf.app_env,
            embed_provider=conf.embed_provider,
            embed_model=conf.embed_model,
            embed_dim=conf.embed_dim,
            rerank_provider=conf.rerank_provider,
            rerank_model=conf.rerank_model,
            llm_model=conf.llm_model,
            llm_temperature=conf.llm_temperature,
        ).model_dump()
    )


@router.get("/banner", response_model=ApiEnvelope, summary="工作台横幅文案（无菜单码）")
async def banner(principal: PrincipalDep, session: SessionDep) -> ApiEnvelope:
    text = await service.get_str(session, "demo.banner", default="")
    return ok({"text": text, "enabled": bool(text)})


@router.get("/oper-logs", response_model=ApiEnvelope, summary="操作日志")
async def list_oper_logs(
    principal: LogAccess,
    session: SessionDep,
    module: Annotated[str | None, Query(max_length=32)] = None,
    action: Annotated[str | None, Query(max_length=32)] = None,
    user_id: Annotated[int | None, Query(ge=1)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await service.list_oper_logs(
        session,
        module=module,
        action=action,
        user_id=user_id,
        page=page,
        page_size=page_size,
    )
    page_result = PageResult[OperLogOut](
        items=[OperLogOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    return ok(page_result.model_dump())
