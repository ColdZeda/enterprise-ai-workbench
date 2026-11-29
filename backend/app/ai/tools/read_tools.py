"""只读工具：查库存、查供应商、查历史价、查在途申请。

每个工具都必须过**行级数据权限**（plan §5.2）。主数据（物料/供应商）没有"归属"概念，
按功能权限收口即可；采购申请有 `dept_id` / `applicant_id`，必须走 `apply_scope`。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.ai.policy import ToolPolicy
from app.ai.tools.base import ToolContext, ToolSpec
from app.ai.tools.registry import register
from app.core.menus import Menu
from app.core.scope import apply_scope
from app.models.purchase import (
    APPROVAL_PENDING,
    Item,
    PurchaseRequest,
    PurchaseRequestItem,
    Receipt,
    ReceiptItem,
    Supplier,
)

_MAX_ROWS = 20


async def query_stock(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    below_safety = bool(args.get("below_safety", False))
    keyword = args.get("keyword")

    stmt = select(Item).where(Item.status == 1)
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(Item.name.like(like) | Item.code.like(like))
    if below_safety:
        stmt = stmt.where(Item.stock_num < Item.safety_stock)
    rows = (await ctx.session.execute(stmt.order_by(Item.id).limit(_MAX_ROWS))).scalars().all()

    return {
        "below_safety": below_safety,
        "items": [
            {
                "id": row.id,
                "code": row.code,
                "name": row.name,
                "unit": row.unit,
                "stock_num": str(row.stock_num),
                "safety_stock": str(row.safety_stock),
                "purchase_price": str(row.purchase_price),
            }
            for row in rows
        ],
    }


async def query_supplier(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    keyword = args.get("keyword")
    stmt = select(Supplier).where(Supplier.status == 1)
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(Supplier.name.like(like) | Supplier.code.like(like))
    rows = (await ctx.session.execute(stmt.order_by(Supplier.id).limit(_MAX_ROWS))).scalars().all()
    return {
        "items": [
            {
                "id": row.id,
                "code": row.code,
                "name": row.name,
                "credit_days": row.credit_days,
                "contact_name": row.contact_name,
                "contact_phone": row.contact_phone,
            }
            for row in rows
        ]
    }


async def query_price_history(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """某物料最近几次采购价（按收货单倒序）。价格是供应商报价，属敏感项，只在工具里给。"""
    item_id = args.get("item_id")
    item_code = args.get("item_code")

    item = None
    if isinstance(item_id, int):
        item = await ctx.session.get(Item, item_id)
    elif isinstance(item_code, str) and item_code:
        item = (
            await ctx.session.execute(select(Item).where(Item.code == item_code))
        ).scalar_one_or_none()

    if item is None:
        return {"item_code": item_code, "items": []}

    stmt = (
        select(
            ReceiptItem.unit_cost,
            Receipt.receipt_no,
            Receipt.id.label("receipt_id"),
            PurchaseRequest.no,
        )
        .join(PurchaseRequestItem, ReceiptItem.request_item_id == PurchaseRequestItem.id)
        .join(PurchaseRequest, PurchaseRequestItem.request_id == PurchaseRequest.id)
        .join(Receipt, ReceiptItem.receipt_id == Receipt.id)
        .where(ReceiptItem.item_id == item.id)
        .order_by(Receipt.id.desc())
        .limit(5)
    )
    rows = (await ctx.session.execute(stmt)).all()
    return {
        "item_id": item.id,
        "item_code": item.code,
        "item_name": item.name,
        "items": [
            {
                "unit_price": str(row.unit_cost),
                "receipt_no": row.receipt_no,
                "no": row.no,
            }
            for row in rows
        ],
    }


async def query_pending_requests(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    stmt = select(PurchaseRequest).where(PurchaseRequest.approval_status == APPROVAL_PENDING)
    stmt = apply_scope(
        stmt,
        ctx.principal,
        entity=PurchaseRequest,
        owner_field="applicant_id",
        dept_field="dept_id",
    )
    rows = (
        (await ctx.session.execute(stmt.order_by(PurchaseRequest.id.desc()).limit(_MAX_ROWS)))
        .scalars()
        .all()
    )
    return {
        "items": [
            {
                "id": row.id,
                "no": row.no,
                "total_amount": str(row.total_amount),
                "approval_status": row.approval_status,
                "receipt_status": row.receipt_status,
            }
            for row in rows
        ]
    }


register(
    ToolSpec(
        name="query_stock",
        policy=ToolPolicy.READ,
        menu_code=Menu.STOCK,
        description="查询物料库存；below_safety=true 时只返回低于安全线的物料。",
        parameters={
            "type": "object",
            "properties": {
                "below_safety": {"type": "boolean", "description": "只看低于安全线的"},
                "keyword": {"type": "string", "description": "按名称或编码筛选"},
            },
            "required": [],
        },
        handler=query_stock,
    )
)

register(
    ToolSpec(
        name="query_supplier",
        policy=ToolPolicy.READ,
        menu_code=Menu.SUPPLIER,
        description="查询供应商列表，含账期与联系方式。",
        parameters={
            "type": "object",
            "properties": {"keyword": {"type": "string", "description": "按名称或编码筛选"}},
            "required": [],
        },
        handler=query_supplier,
    )
)

register(
    ToolSpec(
        name="query_price_history",
        policy=ToolPolicy.READ,
        menu_code=Menu.ITEM,
        description="查询某个物料最近 5 次采购单价；item_id 与 item_code 传一个即可。",
        parameters={
            "type": "object",
            "properties": {
                "item_id": {"type": "integer", "description": "物料 ID"},
                "item_code": {"type": "string", "description": "物料编码，如 IT-002"},
            },
            "required": [],
        },
        handler=query_price_history,
    )
)

register(
    ToolSpec(
        name="query_pending_requests",
        policy=ToolPolicy.READ,
        menu_code=Menu.PURCHASE_REQUEST,
        description="查询待审批的采购申请（受数据权限限制）。",
        parameters={"type": "object", "properties": {}, "required": []},
        handler=query_pending_requests,
    )
)
