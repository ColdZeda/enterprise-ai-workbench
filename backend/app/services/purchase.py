"""采购申请的生命周期。

状态机（plan §4.1）：

    draft ──submit──> pending ──approve──> approved
      ^                 │                    │
      │                 └──reject──> rejected│
      │                        │            │
      └──────reopen────────────┘            │
                                            └──cancel（未收货时）

规则落点：
- **金额永远服务端重算**，客户端传的 amount 直接丢弃。
- **只有 `draft` 可编辑**；`rejected` 要先 `reopen` 回 `draft` 且 `version+1`。
- 每次状态变更都 `version+1`，客户端版本不符即 409。
- 审批人可以是申请人自己（plan §12 决定 11：任意有 `purchase:approve` 权限者）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import Select, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.core.principal import Principal
from app.core.scope import apply_scope, ensure_visible
from app.models.base import STATUS_ENABLED
from app.models.purchase import (
    APPROVAL_APPROVED,
    APPROVAL_CANCELLED,
    APPROVAL_DRAFT,
    APPROVAL_PENDING,
    APPROVAL_REJECTED,
    APPROVAL_SECOND_LEVEL_THRESHOLD,
    RECEIPT_STATUS_FULL,
    RECEIPT_STATUS_NONE,
    Item,
    PurchaseApproval,
    PurchaseRequest,
    PurchaseRequestItem,
    Supplier,
)
from app.schemas.purchase import RequestIn, RequestItemIn, RequestUpdate
from app.services import settings as settings_service
from app.services.numbering import next_no

CENT = Decimal("0.01")


def money(value: Decimal) -> Decimal:
    """金额统一到分，四舍五入。绝不出现 1.005 变 1.00 还是 1.01 的争论。"""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def line_amount(qty: Decimal, unit_price: Decimal) -> Decimal:
    return money(qty * unit_price)


def _scope(stmt: Select[Any], principal: Principal) -> Select[Any]:
    return apply_scope(
        stmt, principal, entity=PurchaseRequest, owner_field="applicant_id", dept_field="dept_id"
    )


async def _load_supplier(session: AsyncSession, supplier_id: int) -> Supplier:
    supplier = await session.get(Supplier, supplier_id)
    if supplier is None or supplier.status != STATUS_ENABLED:
        raise BadRequestError("供应商不存在或已停用")
    return supplier


async def _build_items(
    session: AsyncSession, principal: Principal, raw_items: list[RequestItemIn]
) -> tuple[list[PurchaseRequestItem], Decimal]:
    """校验明细并按物料取价，返回（明细行, 合计）。"""
    seen: set[int] = set()
    items: list[PurchaseRequestItem] = []
    total = Decimal("0")

    for line_no, raw in enumerate(raw_items, start=1):
        if raw.item_id in seen:
            raise BadRequestError(f"物料重复：第 {line_no} 行与前面重复，请合并数量")
        seen.add(raw.item_id)

        item = await session.get(Item, raw.item_id)
        if item is None or item.status != STATUS_ENABLED:
            raise BadRequestError(f"物料不存在或已停用：id={raw.item_id}")

        unit_price = raw.unit_price if raw.unit_price is not None else item.purchase_price
        amount = line_amount(raw.qty, unit_price)
        total += amount
        items.append(
            PurchaseRequestItem(
                item_id=item.id,
                line_no=line_no,
                qty=raw.qty,
                unit_price=unit_price,
                amount=amount,
                remark=raw.remark,
            )
        )
    return items, money(total)


async def approval_threshold(session: AsyncSession) -> Decimal:
    """二级审批门槛：**从 `sys_config` 读，读不到退回代码里的 5000**。

    门槛放库里是为了"改完不重启就生效"（演示时能现场改一条配置给面试官看），
    但默认值必须留在代码里——配置表空着（新库、种子没跑、被人删了一行）时，
    业务不能因为缺一条配置就起不来。
    """
    return await settings_service.get_decimal(
        session, "purchase.approval_threshold", default=APPROVAL_SECOND_LEVEL_THRESHOLD
    )


async def create_request(
    session: AsyncSession, principal: Principal, data: RequestIn
) -> PurchaseRequest:
    await _load_supplier(session, data.supplier_id)
    items, total = await _build_items(session, principal, data.items)
    threshold = await approval_threshold(session)

    request = PurchaseRequest(
        no=await next_no(session, "pr"),
        dept_id=data.dept_id if data.dept_id is not None else principal.dept_id,
        applicant_id=principal.user_id,
        supplier_id=data.supplier_id,
        approval_status=APPROVAL_DRAFT,
        receipt_status=RECEIPT_STATUS_NONE,
        total_amount=total,
        need_second_level=total > threshold,
        reason=data.reason,
        remark=data.remark,
        version=0,
    )
    session.add(request)
    await session.flush()
    for item in items:
        item.request_id = request.id
        session.add(item)
    await session.commit()
    await session.refresh(request)
    return request


async def get_request(
    session: AsyncSession,
    principal: Principal,
    request_id: int,
    *,
    for_update: bool = False,
    check_scope: bool = True,
) -> PurchaseRequest:
    """按 ID 取申请；默认做数据范围判断。

    `check_scope=False` 只留给以 `inv:stock` 为准的仓库收货动作（`post_receipt` /
    `reverse_receipt`）：收货是跨部门的仓库动作，和 `so:ship` 的 `ship_order` 同口径。
    普通申请 CRUD / 审批不得传 False。
    """
    stmt = select(PurchaseRequest).where(PurchaseRequest.id == request_id)
    if for_update:
        stmt = stmt.with_for_update()
    request = (await session.execute(stmt)).scalar_one_or_none()
    if request is None:
        raise NotFoundError("采购申请不存在")
    if check_scope and not ensure_visible(
        principal, dept_id=request.dept_id, owner_id=request.applicant_id
    ):
        raise NotFoundError("采购申请不存在")
    return request


async def list_items(session: AsyncSession, request_id: int) -> list[PurchaseRequestItem]:
    result = await session.execute(
        select(PurchaseRequestItem)
        .where(PurchaseRequestItem.request_id == request_id)
        .order_by(PurchaseRequestItem.line_no)
    )
    return list(result.scalars().all())


async def list_requests(
    session: AsyncSession,
    principal: Principal,
    *,
    approval_status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[PurchaseRequest], int]:
    stmt = _scope(select(PurchaseRequest), principal)
    if approval_status:
        stmt = stmt.where(PurchaseRequest.approval_status == approval_status)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    result = await session.execute(
        stmt.order_by(PurchaseRequest.id.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return list(result.scalars().all()), int(total or 0)


async def list_pending_receipt_requests(
    session: AsyncSession, *, page: int = 1, page_size: int = 20
) -> tuple[list[PurchaseRequest], int]:
    """仓库视角的待收货申请：全企业「已通过且未收满」。

    刻意**不套数据范围**：收货是 `inv:stock` 的仓库动作，仓管要能看到所有部门的申请；
    准入由路由上的 `require_menu(Menu.STOCK)` 负责（与销售待出库 `for_shipping` 同理）。
    这不是采购申请列表的替代品。
    """
    stmt = select(PurchaseRequest).where(
        PurchaseRequest.approval_status == APPROVAL_APPROVED,
        PurchaseRequest.receipt_status != RECEIPT_STATUS_FULL,
    )
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    result = await session.execute(
        stmt.order_by(PurchaseRequest.id.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return list(result.scalars().all()), int(total or 0)


async def items_by_request(
    session: AsyncSession, request_ids: list[int]
) -> dict[int, list[PurchaseRequestItem]]:
    """批量取多张申请的明细（待收货列表要一次带全，避免逐单 N+1 和借详情接口）。"""
    if not request_ids:
        return {}
    result = await session.execute(
        select(PurchaseRequestItem)
        .where(PurchaseRequestItem.request_id.in_(request_ids))
        .order_by(PurchaseRequestItem.request_id, PurchaseRequestItem.line_no)
    )
    grouped: dict[int, list[PurchaseRequestItem]] = {}
    for item in result.scalars().all():
        grouped.setdefault(item.request_id, []).append(item)
    return grouped


def _check_version(request: PurchaseRequest, expected: int) -> None:
    if request.version != expected:
        raise ConflictError(
            f"单据已变化（当前版本 {request.version}，你提交的是 {expected}），请刷新后重试"
        )


async def update_request(
    session: AsyncSession, principal: Principal, request_id: int, data: RequestUpdate
) -> PurchaseRequest:
    request = await get_request(session, principal, request_id, for_update=True)
    if request.approval_status != APPROVAL_DRAFT:
        raise ConflictError("只有草稿状态可以编辑")
    _check_version(request, data.version)

    if data.supplier_id is not None:
        await _load_supplier(session, data.supplier_id)
        request.supplier_id = data.supplier_id
    if data.dept_id is not None:
        request.dept_id = data.dept_id
    if data.reason is not None:
        request.reason = data.reason
    if data.remark is not None:
        request.remark = data.remark

    if data.items is not None:
        items, total = await _build_items(session, principal, data.items)
        await session.execute(
            delete(PurchaseRequestItem).where(PurchaseRequestItem.request_id == request.id)
        )
        for item in items:
            item.request_id = request.id
            session.add(item)
        request.total_amount = total
        request.need_second_level = total > await approval_threshold(session)

    request.version += 1
    await session.commit()
    await session.refresh(request)
    return request


async def submit_request(
    session: AsyncSession, principal: Principal, request_id: int, version: int
) -> PurchaseRequest:
    request = await get_request(session, principal, request_id, for_update=True)
    if request.approval_status != APPROVAL_DRAFT:
        raise ConflictError("只有草稿可以提交审批；被驳回的单据请先「退回草稿」")
    _check_version(request, version)

    count = (
        await session.execute(
            select(func.count())
            .select_from(PurchaseRequestItem)
            .where(PurchaseRequestItem.request_id == request.id)
        )
    ).scalar_one()
    if not count:
        raise BadRequestError("没有明细的申请不能提交")

    request.approval_status = APPROVAL_PENDING
    request.submitted_at = datetime.now(UTC)
    request.version += 1
    await session.commit()
    await session.refresh(request)
    return request


async def reopen_request(
    session: AsyncSession, principal: Principal, request_id: int, version: int
) -> PurchaseRequest:
    """被驳回后回到草稿，显式操作，`version+1`（plan §4.1）。"""
    request = await get_request(session, principal, request_id, for_update=True)
    if request.approval_status != APPROVAL_REJECTED:
        raise ConflictError("只有被驳回的申请可以退回草稿")
    _check_version(request, version)
    request.approval_status = APPROVAL_DRAFT
    request.version += 1
    await session.commit()
    await session.refresh(request)
    return request


async def _record_approval(
    session: AsyncSession,
    request: PurchaseRequest,
    principal: Principal,
    *,
    action: str,
    comment: str | None,
) -> None:
    # 第几次提交：已有记录的最大 attempt_no + 1，历史不覆盖
    last_attempt = (
        await session.execute(
            select(func.max(PurchaseApproval.attempt_no)).where(
                PurchaseApproval.request_id == request.id
            )
        )
    ).scalar_one()
    attempt_no = int(last_attempt or 0) + 1
    session.add(
        PurchaseApproval(
            request_id=request.id,
            attempt_no=attempt_no,
            step=1,
            approver_id=principal.user_id,
            action=action,
            comment=comment,
            acted_at=datetime.now(UTC),
        )
    )


async def approve_request(
    session: AsyncSession, principal: Principal, request_id: int, version: int, comment: str | None
) -> PurchaseRequest:
    request = await get_request(session, principal, request_id, for_update=True)
    if request.approval_status != APPROVAL_PENDING:
        raise ConflictError("只有待审批的申请可以审批")
    _check_version(request, version)

    await _record_approval(session, request, principal, action="approve", comment=comment)
    request.approval_status = APPROVAL_APPROVED
    request.approved_at = datetime.now(UTC)
    request.version += 1
    await session.commit()
    await session.refresh(request)
    return request


async def reject_request(
    session: AsyncSession, principal: Principal, request_id: int, version: int, comment: str | None
) -> PurchaseRequest:
    request = await get_request(session, principal, request_id, for_update=True)
    if request.approval_status != APPROVAL_PENDING:
        raise ConflictError("只有待审批的申请可以驳回")
    _check_version(request, version)
    if not comment:
        # 驳回必须说明理由：否则申请人只看到"被拒"，无从修改
        raise BadRequestError("驳回必须填写理由")

    await _record_approval(session, request, principal, action="reject", comment=comment)
    request.approval_status = APPROVAL_REJECTED
    request.version += 1
    await session.commit()
    await session.refresh(request)
    return request


async def cancel_request(
    session: AsyncSession, principal: Principal, request_id: int, version: int
) -> PurchaseRequest:
    request = await get_request(session, principal, request_id, for_update=True)
    if request.receipt_status != RECEIPT_STATUS_NONE:
        raise ConflictError("已收货的申请不能取消，请先撤销收货")
    if request.approval_status not in (APPROVAL_DRAFT, APPROVAL_PENDING, APPROVAL_APPROVED):
        raise ConflictError("当前状态不能取消")
    _check_version(request, version)

    request.approval_status = APPROVAL_CANCELLED
    request.cancelled_at = datetime.now(UTC)
    request.version += 1
    await session.commit()
    await session.refresh(request)
    return request


async def delete_request(session: AsyncSession, principal: Principal, request_id: int) -> None:
    request = await get_request(session, principal, request_id, for_update=True)
    if request.approval_status != APPROVAL_DRAFT:
        # plan §4.1：进入流程后不删除，只取消/撤销
        raise ConflictError("只有草稿可以删除；已提交的单据请走「取消」")
    await session.delete(request)
    await session.commit()


async def request_detail(
    session: AsyncSession, principal: Principal, request_id: int
) -> tuple[PurchaseRequest, list[PurchaseRequestItem], list[PurchaseApproval]]:
    request = await get_request(session, principal, request_id)
    items = await list_items(session, request.id)
    approvals = list(
        (
            await session.execute(
                select(PurchaseApproval)
                .where(PurchaseApproval.request_id == request.id)
                .order_by(PurchaseApproval.attempt_no, PurchaseApproval.step)
            )
        )
        .scalars()
        .all()
    )
    return request, items, approvals
