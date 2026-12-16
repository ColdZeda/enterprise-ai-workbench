"""采购链接口：申请、审批、收货、撤销收货。

权限分档（plan §6.1）：
- 看/建/改申请 → `purchase:request`
- 审批 → `purchase:approve`
- 收货与撤销 → `inv:stock`（仓管的活，不是采购的活）
- 待收货入口和收货 / 撤销动作均为仓库视角（全企业、不套部门范围），见 D-042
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
from app.schemas.common import OkResult, PageResult
from app.schemas.purchase import (
    ReceiptOut,
    RequestActionIn,
    RequestIn,
    RequestItemOut,
    RequestOut,
    RequestUpdate,
)
from app.services import purchase as purchase_service
from app.services import receipt as receipt_service

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
RequestAccess = Annotated[Principal, Depends(require_menu(Menu.PURCHASE_REQUEST))]
ApproveAccess = Annotated[Principal, Depends(require_menu(Menu.PURCHASE_APPROVE))]
StockAccess = Annotated[Principal, Depends(require_menu(Menu.STOCK))]

NO_ITEMS: list[RequestItemOut] = []


def _request_out(request: object, items: list[RequestItemOut] | None = None) -> dict[str, object]:
    data = RequestOut.model_validate(request).model_dump()
    data["items"] = items or NO_ITEMS
    return data


@router.get("/requests", response_model=ApiEnvelope, summary="采购申请列表")
async def list_requests(
    principal: RequestAccess,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    approval_status: Annotated[str | None, Query(max_length=20)] = None,
) -> ApiEnvelope:
    rows, total = await purchase_service.list_requests(
        session, principal, approval_status=approval_status, page=page, page_size=page_size
    )
    return ok(
        PageResult[RequestOut](
            items=[RequestOut.model_validate(r) for r in rows],
            total=total,
            page=page,
            page_size=page_size,
        ).model_dump()
    )


@router.post("/requests", response_model=ApiEnvelope, summary="新建采购申请（草稿）")
async def create_request(
    payload: RequestIn, principal: RequestAccess, session: SessionDep
) -> ApiEnvelope:
    request = await purchase_service.create_request(session, principal, payload)
    items = await purchase_service.list_items(session, request.id)
    return ok(_request_out(request, [RequestItemOut.model_validate(i) for i in items]))


@router.get("/requests/{request_id}", response_model=ApiEnvelope, summary="采购申请详情")
async def get_request(
    request_id: int, principal: RequestAccess, session: SessionDep
) -> ApiEnvelope:
    request, items, approvals = await purchase_service.request_detail(
        session, principal, request_id
    )
    data = _request_out(request, [RequestItemOut.model_validate(i) for i in items])
    data["approvals"] = [
        {
            "attempt_no": a.attempt_no,
            "step": a.step,
            "approver_id": a.approver_id,
            "action": a.action,
            "comment": a.comment,
            "acted_at": a.acted_at.isoformat(),
        }
        for a in approvals
    ]
    return ok(data)


@router.put("/requests/{request_id}", response_model=ApiEnvelope, summary="修改草稿")
async def update_request(
    request_id: int, payload: RequestUpdate, principal: RequestAccess, session: SessionDep
) -> ApiEnvelope:
    request = await purchase_service.update_request(session, principal, request_id, payload)
    items = await purchase_service.list_items(session, request.id)
    return ok(_request_out(request, [RequestItemOut.model_validate(i) for i in items]))


@router.post("/requests/{request_id}/submit", response_model=ApiEnvelope, summary="提交审批")
async def submit_request(
    request_id: int, payload: RequestActionIn, principal: RequestAccess, session: SessionDep
) -> ApiEnvelope:
    request = await purchase_service.submit_request(session, principal, request_id, payload.version)
    return ok(_request_out(request))


@router.post("/requests/{request_id}/reopen", response_model=ApiEnvelope, summary="退回草稿")
async def reopen_request(
    request_id: int, payload: RequestActionIn, principal: RequestAccess, session: SessionDep
) -> ApiEnvelope:
    request = await purchase_service.reopen_request(session, principal, request_id, payload.version)
    return ok(_request_out(request))


@router.post("/requests/{request_id}/approve", response_model=ApiEnvelope, summary="审批通过")
async def approve_request(
    request_id: int, payload: RequestActionIn, principal: ApproveAccess, session: SessionDep
) -> ApiEnvelope:
    request = await purchase_service.approve_request(
        session, principal, request_id, payload.version, payload.comment
    )
    return ok(_request_out(request))


@router.post("/requests/{request_id}/reject", response_model=ApiEnvelope, summary="审批驳回")
async def reject_request(
    request_id: int, payload: RequestActionIn, principal: ApproveAccess, session: SessionDep
) -> ApiEnvelope:
    request = await purchase_service.reject_request(
        session, principal, request_id, payload.version, payload.comment
    )
    return ok(_request_out(request))


@router.post("/requests/{request_id}/cancel", response_model=ApiEnvelope, summary="取消申请")
async def cancel_request(
    request_id: int, payload: RequestActionIn, principal: RequestAccess, session: SessionDep
) -> ApiEnvelope:
    request = await purchase_service.cancel_request(session, principal, request_id, payload.version)
    return ok(_request_out(request))


@router.delete("/requests/{request_id}", response_model=ApiEnvelope, summary="删除草稿")
async def delete_request(
    request_id: int, principal: RequestAccess, session: SessionDep
) -> ApiEnvelope:
    await purchase_service.delete_request(session, principal, request_id)
    return ok(OkResult().model_dump())


# ------------------------------------------------------------------ 收货


@router.post("/requests/{request_id}/receive", response_model=ApiEnvelope, summary="整单收货")
async def receive_request(
    request_id: int, principal: StockAccess, session: SessionDep
) -> ApiEnvelope:
    receipt = await receipt_service.post_receipt(session, principal, request_id)
    _, items = await receipt_service.receipt_detail(session, receipt.id)
    data = ReceiptOut.model_validate(receipt).model_dump()
    data["items"] = [
        {
            "id": i.id,
            "request_item_id": i.request_item_id,
            "item_id": i.item_id,
            "qty": str(i.qty),
            "unit_cost": str(i.unit_cost),
            "amount": str(i.amount),
        }
        for i in items
    ]
    return ok(data)


@router.get("/receipts", response_model=ApiEnvelope, summary="收货单列表")
async def list_receipts(
    principal: StockAccess,
    session: SessionDep,
    request_id: Annotated[int | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await receipt_service.list_receipts(
        session, principal, request_id=request_id, page=page, page_size=page_size
    )
    return ok(
        PageResult[ReceiptOut](
            items=[ReceiptOut.model_validate(r) for r in rows],
            total=total,
            page=page,
            page_size=page_size,
        ).model_dump()
    )


@router.get("/receipts/pending", response_model=ApiEnvelope, summary="待收货申请（仓库视角）")
async def list_pending_receipts(
    principal: StockAccess,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    """以 inv:stock 为准的待收货入口：全企业已通过且未收满，不借采购申请列表的权限/范围。"""
    rows, total = await purchase_service.list_pending_receipt_requests(
        session, page=page, page_size=page_size
    )
    grouped = await purchase_service.items_by_request(session, [row.id for row in rows])
    items = [
        RequestOut.model_validate(row).model_copy(
            update={
                "items": [RequestItemOut.model_validate(line) for line in grouped.get(row.id, [])]
            }
        )
        for row in rows
    ]
    return ok(
        PageResult[RequestOut](
            items=items, total=total, page=page, page_size=page_size
        ).model_dump()
    )


@router.get("/receipts/{receipt_id}", response_model=ApiEnvelope, summary="收货单详情")
async def get_receipt(receipt_id: int, principal: StockAccess, session: SessionDep) -> ApiEnvelope:
    receipt, items = await receipt_service.receipt_detail(session, receipt_id)
    payable = await receipt_service.payable_of_receipt(session, receipt_id)
    data = ReceiptOut.model_validate(receipt).model_dump()
    data["items"] = [
        {
            "id": i.id,
            "request_item_id": i.request_item_id,
            "item_id": i.item_id,
            "qty": str(i.qty),
            "unit_cost": str(i.unit_cost),
            "amount": str(i.amount),
        }
        for i in items
    ]
    data["payable"] = (
        None
        if payable is None
        else {
            "id": payable.id,
            "amount": str(payable.amount),
            "paid_amount": str(payable.paid_amount),
            "status": payable.status,
            "due_date": payable.due_date.isoformat(),
        }
    )
    return ok(data)


@router.post("/receipts/{receipt_id}/reverse", response_model=ApiEnvelope, summary="撤销收货")
async def reverse_receipt(
    receipt_id: int, principal: StockAccess, session: SessionDep
) -> ApiEnvelope:
    receipt = await receipt_service.reverse_receipt(session, principal, receipt_id)
    return ok(ReceiptOut.model_validate(receipt).model_dump())
