"""智能体任务接口：任务管理 + 立即执行 + 执行日志。

日志走抽屉，不单设菜单码——`agent:task` 一个码管两件事。
"""

from __future__ import annotations

from datetime import time
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import require_menu
from app.core.errors import BadRequestError, NotFoundError
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.models.agent import TEMPLATES, AgentTask
from app.schemas.agent import LogOut, TaskIn, TaskOut, TemplateOut
from app.schemas.common import PageResult
from app.services import agent as service

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
AgentAccess = Annotated[Principal, Depends(require_menu(Menu.AGENT_TASK))]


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
