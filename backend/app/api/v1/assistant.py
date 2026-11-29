"""AI 助手接口：问答、台账、草稿箱。

设计上刻意收紧的东西：

- **没有**"执行 AI 建议""直接建单"这类接口。`confirm` 产出的是**采购申请草稿**，
  提交审批仍然走 `/purchase/requests/{id}/submit`（人工动作，CSRF + 菜单码）。
- `confirm` 的入参只有 `version + idempotency_key`。
  **不接受任何 payload / diff / 金额**——那些都必须从草稿里读（plan §5.3）。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.ledger import record_action
from app.ai.policy import ToolPolicy
from app.ai.scenes import Scene
from app.ai.tools import registry
from app.ai.tools.base import ToolContext
from app.core.db import get_session
from app.core.deps import require_menu
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.schemas.assistant import (
    ActionOut,
    AskIn,
    AskOut,
    DraftConfirmIn,
    DraftConfirmOut,
    DraftOut,
    DraftRejectIn,
    DraftSuggestIn,
)
from app.schemas.common import PageResult
from app.services import assistant as assistant_service
from app.services import draft as draft_service

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
AssistantAccess = Annotated[Principal, Depends(require_menu(Menu.TODO))]
DraftAccess = Annotated[Principal, Depends(require_menu(Menu.PURCHASE_REQUEST))]


@router.post("/ask", response_model=ApiEnvelope, summary="问一句（只读工具）")
async def ask(payload: AskIn, principal: AssistantAccess, session: SessionDep) -> ApiEnvelope:
    result = await assistant_service.ask(
        session, principal, scene=payload.scene, message=payload.message
    )
    return ok(
        AskOut(
            reply=result.reply,
            scene=result.scene.value,
            provider=result.provider,
            degraded=result.degraded,
            fallback_reason=result.fallback_reason,
            tool_trace=result.tool_trace,
            action_ids=result.action_ids,
        ).model_dump()
    )


@router.get("/actions", response_model=ApiEnvelope, summary="AI 动作台账")
async def list_actions(
    principal: AssistantAccess,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await assistant_service.list_actions(
        session, principal, page=page, page_size=page_size
    )
    return ok(
        PageResult[ActionOut](
            items=[ActionOut.model_validate(row) for row in rows],
            total=total,
            page=page,
            page_size=page_size,
        ).model_dump()
    )


@router.get("/scenes", response_model=ApiEnvelope, summary="可用场景")
async def scenes(principal: AssistantAccess, session: SessionDep) -> ApiEnvelope:
    """每个场景带上"当前登录者可用的工具"，前端浮层据此决定给不给按钮。"""
    data = []
    for scene in Scene:
        specs = registry.allowed_for(scene, principal)
        data.append(
            {
                "scene": scene.value,
                "tools": [{"name": s.name, "policy": s.policy.value} for s in specs],
            }
        )
    return ok(data)


# ------------------------------------------------------------------ 草稿


@router.post("/drafts/suggest", response_model=ApiEnvelope, summary="生成采购草稿（确定性入口）")
async def suggest_draft(
    payload: DraftSuggestIn, principal: AssistantAccess, session: SessionDep
) -> ApiEnvelope:
    """不经过模型也能造草稿：走的是**同一个 draft 档工具**，不是另一条写入路径。

    准入放到工具里（而不是只靠路由依赖），是为了让"越权尝试"也进台账：
    低权限用户请求建单必须被拒**且留痕**，这正是 plan §7 期二门槛的一条。
    """
    ctx = ToolContext(session=session, principal=principal)
    tool_args = {
        "items": [line.model_dump(exclude_none=True) for line in payload.items],
        "supplier_id": payload.supplier_id,
        "reason": payload.reason,
    }
    try:
        result = await registry.invoke(
            "draft_purchase_request",
            tool_args,
            ctx,
            scene=Scene.PURCHASE_REPLENISH,
        )
    except Exception as exc:
        await record_action(
            session,
            principal=principal,
            tool_name="draft_purchase_request",
            policy=ToolPolicy.DRAFT,
            args=tool_args,
            result=None,
            succeeded=False,
            error=f"{type(exc).__name__}: {exc}",
        )
        await session.commit()
        raise
    draft, _action = await draft_service.get_draft(session, int(result["draft_id"]))
    return ok(DraftOut.model_validate(draft_service.draft_to_out(draft)).model_dump())


@router.get("/drafts", response_model=ApiEnvelope, summary="待审草稿箱")
async def list_drafts(
    principal: DraftAccess,
    session: SessionDep,
    status: Annotated[str | None, Query(max_length=20)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await draft_service.list_drafts(
        session, principal, status=status, page=page, page_size=page_size
    )
    return ok(
        PageResult[DraftOut](
            items=[DraftOut.model_validate(draft_service.draft_to_out(r)) for r in rows],
            total=total,
            page=page,
            page_size=page_size,
        ).model_dump()
    )


@router.get("/drafts/{draft_id}", response_model=ApiEnvelope, summary="草稿详情（含依据与变更）")
async def get_draft(draft_id: int, principal: DraftAccess, session: SessionDep) -> ApiEnvelope:
    draft, action = await draft_service.get_draft(session, draft_id)
    draft_service.assert_owner(principal, action)
    data = draft_service.draft_to_out(draft)
    data["changes"] = await draft_service.changes_of_draft(session, draft_id)
    return ok(data)


@router.post("/drafts/{draft_id}/confirm", response_model=ApiEnvelope, summary="确认草稿")
async def confirm_draft(
    draft_id: int,
    payload: DraftConfirmIn,
    principal: DraftAccess,
    session: SessionDep,
) -> ApiEnvelope:
    draft, request = await draft_service.confirm_draft(
        session, principal, draft_id=draft_id, version=payload.version
    )
    return ok(
        DraftConfirmOut(
            draft_id=draft.id,
            request_id=request.id,
            request_no=request.no,
            total_amount=str(request.total_amount),
            approval_status=request.approval_status,
            note="已生成采购申请草稿，提交审批是下一步人工动作",
        ).model_dump()
    )


@router.post("/drafts/{draft_id}/reject", response_model=ApiEnvelope, summary="驳回草稿")
async def reject_draft(
    draft_id: int,
    payload: DraftRejectIn,
    principal: DraftAccess,
    session: SessionDep,
) -> ApiEnvelope:
    draft = await draft_service.reject_draft(
        session, principal, draft_id=draft_id, comment=payload.comment
    )
    return ok(DraftOut.model_validate(draft_service.draft_to_out(draft)).model_dump())
