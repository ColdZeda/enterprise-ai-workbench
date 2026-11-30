"""智能体任务接口：任务管理 + 立即执行 + 执行日志。

日志走抽屉，不单设菜单码——`agent:task` 一个码管两件事。

4B 起同一个前缀下还有**搭建**：`/configs`（可改）与 `/records`（只读试跑记录）。
两件事两个菜单码（`agent:build` / `agent:record`），"能改配置"不该顺手把执行记录也放开。
"""

from __future__ import annotations

from datetime import time
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import get_session
from app.core.deps import require_menu
from app.core.errors import BadRequestError, NotFoundError
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.models.agent import TEMPLATES, AgentTask
from app.schemas.agent import LogOut, TaskIn, TaskOut, TemplateOut
from app.schemas.agent_build import ConfigIn, ConfigOut, RecordOut, RunIn, ToolOut
from app.schemas.common import PageResult
from app.services import agent as service
from app.services import agent_build as build_service

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
AgentAccess = Annotated[Principal, Depends(require_menu(Menu.AGENT_TASK))]
BuildAccess = Annotated[Principal, Depends(require_menu(Menu.AGENT_BUILD))]
RecordAccess = Annotated[Principal, Depends(require_menu(Menu.AGENT_RECORD))]


@router.get("/templates", response_model=ApiEnvelope, summary="模板库")
async def list_templates(principal: AgentAccess) -> ApiEnvelope:
    return ok(
        [
            TemplateOut(key=key, name=value["name"], desc=value["desc"]).model_dump()
            for key, value in TEMPLATES.items()
        ]
    )


@router.get("/tasks", response_model=ApiEnvelope, summary="任务列表")
async def list_tasks(
    principal: AgentAccess,
    session: SessionDep,
    enable: Annotated[int | None, Query(ge=0, le=1)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await service.list_tasks(session, enable=enable, page=page, page_size=page_size)
    page_result = PageResult[TaskOut](
        items=[TaskOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    return ok(page_result.model_dump())


@router.post("/tasks", response_model=ApiEnvelope, summary="新建 / 修改任务")
async def save_task(principal: AgentAccess, session: SessionDep, payload: TaskIn) -> ApiEnvelope:
    if payload.template_key not in TEMPLATES:
        raise BadRequestError(f"未知模板：{payload.template_key}")
    if payload.trigger_type == "daily" and payload.daily_at is None:
        raise BadRequestError("定时任务必须填写执行时刻")

    task = AgentTask(
        agent_name=payload.agent_name.strip(),
        template_key=payload.template_key,
        trigger_type=payload.trigger_type,
        daily_at=payload.daily_at,
        biz_prompt=payload.biz_prompt.strip(),
        enable=payload.enable,
        created_by=principal.user_id,
    )
    session.add(task)
    await session.commit()
    await session.refresh(task)
    return ok(TaskOut.model_validate(task).model_dump())


@router.post("/tasks/{task_id}/enable", response_model=ApiEnvelope, summary="启用 / 停用")
async def toggle_task(
    principal: AgentAccess,
    session: SessionDep,
    task_id: int,
    enable: Annotated[int, Query(ge=0, le=1)] = 1,
) -> ApiEnvelope:
    task = await session.get(AgentTask, task_id)
    if task is None:
        raise NotFoundError("任务不存在")
    task.enable = enable
    await session.commit()
    await session.refresh(task)
    return ok(TaskOut.model_validate(task).model_dump())


@router.post("/tasks/{task_id}/run", response_model=ApiEnvelope, summary="立即执行一次")
async def run_task(principal: AgentAccess, session: SessionDep, task_id: int) -> ApiEnvelope:
    task = await session.get(AgentTask, task_id)
    if task is None:
        raise NotFoundError("任务不存在")
    log = await service.run_task(session, task, trigger_source="manual")
    return ok(LogOut.model_validate(log).model_dump())


@router.get("/logs", response_model=ApiEnvelope, summary="执行日志")
async def list_logs(
    principal: AgentAccess,
    session: SessionDep,
    task_id: Annotated[int | None, Query()] = None,
    status: Annotated[str | None, Query(max_length=16)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await service.list_logs(
        session, task_id=task_id, status=status, page=page, page_size=page_size
    )
    page_result = PageResult[LogOut](
        items=[LogOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    return ok(page_result.model_dump())


@router.get("/defaults", response_model=ApiEnvelope, summary="新建任务的默认文案")
async def defaults(principal: AgentAccess) -> ApiEnvelope:
    """前端"从模板新建"时用它填 `biz_prompt`，避免用户面对空文本框。"""
    return ok(
        {
            "daily_at": time(8, 0).isoformat(),
            "biz_prompt": "请根据系统给出的事实清单，指出今天最该先处理的三件事。",
        }
    )


# ---------------------------------------------------------------- 4B 搭建


@router.get("/tools", response_model=ApiEnvelope, summary="搭建页可用的只读工具")
async def list_tools(principal: BuildAccess) -> ApiEnvelope:
    """工具清单来自服务端白名单（`Scene.AGENT_BUILD`），前端只负责显示。"""
    return ok([ToolOut(**item).model_dump() for item in build_service.allowed_tools()])


@router.get("/configs", response_model=ApiEnvelope, summary="智能体配置列表")
async def list_configs(
    principal: BuildAccess,
    session: SessionDep,
    mode: Annotated[str | None, Query(max_length=16)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await build_service.list_configs(
        session, mode=mode, page=page, page_size=page_size
    )
    page_result = PageResult[ConfigOut](
        items=[ConfigOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    return ok(page_result.model_dump())


@router.post("/configs", response_model=ApiEnvelope, summary="新建 / 修改智能体配置")
async def save_config(
    request: Request,
    principal: BuildAccess,
    session: SessionDep,
    payload: ConfigIn,
) -> ApiEnvelope:
    row = await build_service.save_config(
        session,
        principal,
        config_id=payload.id,
        code=payload.code,
        name=payload.name,
        mode=payload.mode,
        instruction=payload.instruction,
        tools=payload.tools,
        chain=payload.chain,
        enable=payload.enable,
        remark=payload.remark,
    )
    action_word = "新建" if payload.id is None else "修改"
    audit.set_detail(
        request,
        f"{action_word}智能体 {row.code}（{row.mode}，"
        f"{len(row.tools)} 工具 / {len(row.chain)} 步）",
        module="agent",
        action="save_config",
        target_type="agent_config",
        target_id=row.id,
    )
    return ok(ConfigOut.model_validate(row).model_dump())


@router.post("/configs/{config_id}/enable", response_model=ApiEnvelope, summary="启用 / 停用")
async def toggle_config(
    principal: BuildAccess,
    session: SessionDep,
    config_id: int,
    enable: Annotated[int, Query(ge=0, le=1)] = 1,
) -> ApiEnvelope:
    row = await build_service.toggle_config(session, config_id, enable)
    return ok(ConfigOut.model_validate(row).model_dump())


@router.post("/configs/{config_id}/run", response_model=ApiEnvelope, summary="试跑一次")
async def run_config(
    request: Request,
    principal: BuildAccess,
    session: SessionDep,
    config_id: int,
    payload: RunIn,
) -> ApiEnvelope:
    config = await build_service.get_config(session, config_id)
    record = await build_service.run_config(session, principal, config, input_text=payload.input)
    audit.set_detail(
        request,
        f"试跑智能体 {record.config_name}：{len(record.steps)} 步，"
        f"{record.status}，provider={record.provider}",
        module="agent",
        action="run_config",
        target_type="agent_config",
        target_id=config_id,
    )
    return ok(RecordOut.model_validate(record).model_dump())


@router.get("/records", response_model=ApiEnvelope, summary="试跑记录")
async def list_records(
    principal: RecordAccess,
    session: SessionDep,
    config_id: Annotated[int | None, Query()] = None,
    status: Annotated[str | None, Query(max_length=16)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await build_service.list_records(
        session, config_id=config_id, status=status, page=page, page_size=page_size
    )
    page_result = PageResult[RecordOut](
        items=[RecordOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
    return ok(page_result.model_dump())
