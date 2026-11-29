"""draft 档工具：只写 `ai_draft`，**一个字节的业务表都不碰**。

注意这两条工具没有 `write` 权限也不需要有：它们产出的是"建议"，
真正的采购申请由人在草稿箱点确认后才生成（`services/draft.confirm_draft`）。
"""

from __future__ import annotations

from typing import Any

from app.ai.ledger import record_action
from app.ai.policy import ToolPolicy
from app.ai.tools.base import ToolContext, ToolSpec
from app.ai.tools.registry import register
from app.core.errors import BadRequestError
from app.core.menus import Menu
from app.services import draft as draft_service

_LINES_SCHEMA: dict[str, Any] = {
    "type": "array",
    "description": "要采购的物料的明细",
    "items": {
        "type": "object",
        "properties": {
            "item_code": {"type": "string", "description": "物料编码，如 IT-002"},
            "item_id": {"type": "integer", "description": "物料 ID"},
            "qty": {"type": "string", "description": '数量，如 "20"'},
        },
        "required": ["qty"],
    },
}


async def draft_purchase_request(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    lines = args.get("items")
    if not isinstance(lines, list) or not lines:
        raise BadRequestError("draft_purchase_request 需要 items 数组")

    plan = await draft_service.build_purchase_plan(
        ctx.session,
        ctx.principal,
        lines=[row for row in lines if isinstance(row, dict)],
        supplier_id=args.get("supplier_id") if isinstance(args.get("supplier_id"), int) else None,
        reason=args.get("reason") if isinstance(args.get("reason"), str) else None,
    )

    # 先记动作（policy=draft → review_status=pending），再把草稿挂到这条动作上
    action = await record_action(
        ctx.session,
        principal=ctx.principal,
        tool_name="draft_purchase_request",
        policy=ToolPolicy.DRAFT,
        args=args,
        result={"total_amount": str(plan.total), "lines": len(plan.payload["items"])},
        intent="采购补货",
    )
    draft = await draft_service.create_draft(
        ctx.session,
        action_id=action.id,
        principal=ctx.principal,
        plan=plan,
    )
    return {
        "draft_id": draft.id,
        "version": draft.version,
        "status": draft.status,
        "supplier_name": plan.payload["supplier_name"],
        "total_amount": plan.payload["total_amount"],
        "items": plan.payload["items"],
        "expires_at": draft.expires_at.isoformat() if draft.expires_at else None,
        "note": "这只是草稿，需要人工在草稿箱确认后才会生成采购申请",
    }


async def revise_draft(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    draft_id = args.get("draft_id")
    if not isinstance(draft_id, int):
        raise BadRequestError("revise_draft 需要整数 draft_id")

    draft, action = await draft_service.get_draft(ctx.session, draft_id)
    draft_service.assert_owner(ctx.principal, action)

    old_payload = dict(draft.payload or {})
    lines = args.get("items")
    if lines is None:
        # 没给新明细就沿用原来的（只改供应商/理由）
        lines = [
            {
                "item_id": row["item_id"],
                "qty": row["qty"],
                "unit_price": row.get("unit_price"),
            }
            for row in old_payload.get("items") or []
        ]

    plan = await draft_service.build_purchase_plan(
        ctx.session,
        ctx.principal,
        lines=[row for row in lines if isinstance(row, dict)],
        supplier_id=args.get("supplier_id")
        if isinstance(args.get("supplier_id"), int)
        else old_payload.get("supplier_id"),
        reason=(
            args.get("reason") if isinstance(args.get("reason"), str) else old_payload.get("reason")
        ),
    )

    changes = draft_service.diff_payload(old_payload, plan.payload)
    await record_action(
        ctx.session,
        principal=ctx.principal,
        tool_name="revise_draft",
        policy=ToolPolicy.DRAFT,
        args=args,
        result={"draft_id": draft_id, "changes": changes},
        intent="修改草稿",
    )
    updated = await draft_service.revise_draft(ctx.session, draft=draft, plan=plan)
    return {
        "draft_id": updated.id,
        "version": updated.version,
        "status": updated.status,
        "changes": changes,
        "total_amount": plan.payload["total_amount"],
    }


register(
    ToolSpec(
        name="draft_purchase_request",
        policy=ToolPolicy.DRAFT,
        menu_code=Menu.PURCHASE_REQUEST,
        description=(
            "生成采购申请草稿（不会落业务表，需要人工确认）。"
            "适合「库存低于安全线、需要补货」这类请求。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "items": _LINES_SCHEMA,
                "supplier_id": {
                    "type": "integer",
                    "description": "供应商 ID，不传则按最近一次采购推荐",
                },
                "reason": {"type": "string", "description": "采购理由"},
            },
            "required": ["items"],
        },
        handler=draft_purchase_request,
    )
)

register(
    ToolSpec(
        name="revise_draft",
        policy=ToolPolicy.DRAFT,
        menu_code=Menu.PURCHASE_REQUEST,
        description="修改已有草稿的数量/供应商/理由，会返回字段级变更。",
        parameters={
            "type": "object",
            "properties": {
                "draft_id": {"type": "integer", "description": "草稿 ID"},
                "items": _LINES_SCHEMA,
                "supplier_id": {"type": "integer"},
                "reason": {"type": "string"},
            },
            "required": ["draft_id"],
        },
        handler=revise_draft,
    )
)
