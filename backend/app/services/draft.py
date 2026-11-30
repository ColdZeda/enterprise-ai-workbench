"""草稿：AI 唯一的写入落点，也是"人审"这件事的具体形状。

一个草稿 = 一份 `payload`（建议的单据内容）+ 一份 `source_snapshot`（生成时的依据）+ 版本号。

三条不能松的规矩：

1. **确认时只认 `draft_id + version`**。客户端回传的 payload 一律丢弃，
   服务端按草稿里存的 payload 重建单据（plan §5.3、AGENTS.md 红线 11）。
2. **依据变了就标 `stale`**。生成时库存 90、确认时已经 40，那这份建议已经过期，
   不能拿旧结论往下走。
3. **过期 / 驳回 / 已确认的草稿都不能再确认**，且要给出可区分的原因。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.scope import ensure_visible
from app.models.ai import REVIEW_CONFIRMED, REVIEW_REJECTED, AiAction, AiDraft
from app.models.base import STATUS_ENABLED
from app.models.purchase import (
    APPROVAL_DRAFT,
    RECEIPT_STATUS_NONE,
    Item,
    PurchaseRequest,
    PurchaseRequestItem,
    Receipt,
    ReceiptItem,
    Supplier,
)
from app.services.numbering import next_no
from app.services.purchase import approval_threshold, line_amount, money

DRAFT_TYPE_PURCHASE_REQUEST = "purchase_request"

# 草稿状态（与 ai_draft 的 CHECK 约束一致）
DRAFT_PENDING = "pending"
DRAFT_CONFIRMED = "confirmed"
DRAFT_REJECTED = "rejected"
DRAFT_EXPIRED = "expired"
DRAFT_CANCELLED = "cancelled"
DRAFT_STALE = "stale"

DEFAULT_TTL_HOURS = 24


@dataclass(frozen=True, slots=True)
class PurchasePlan:
    payload: dict[str, Any]
    snapshot: dict[str, Any]
    total: Decimal


# ------------------------------------------------------------------ 生成


async def _resolve_item(
    session: AsyncSession, *, item_id: int | None, item_code: str | None
) -> Item:
    item: Item | None = None
    if item_id is not None:
        item = await session.get(Item, item_id)
    elif item_code:
        item = (
            await session.execute(select(Item).where(Item.code == item_code))
        ).scalar_one_or_none()
    if item is None:
        raise BadRequestError(f"物料不存在：{item_code or item_id}")
    if item.status != STATUS_ENABLED:
        raise BadRequestError(f"物料已停用：{item.code}")
    return item


async def _recent_supplier_of(session: AsyncSession, item_ids: list[int]) -> Supplier | None:
    """按"最近一次真的采过这个物料"的供应商来推荐——比瞎猜一个更有依据。"""
    if not item_ids:
        return None
    stmt = (
        select(Supplier)
        .join(PurchaseRequest, PurchaseRequest.supplier_id == Supplier.id)
        .join(Receipt, Receipt.request_id == PurchaseRequest.id)
        .join(ReceiptItem, ReceiptItem.receipt_id == Receipt.id)
        .where(ReceiptItem.item_id.in_(item_ids), Supplier.status == STATUS_ENABLED)
        .order_by(Receipt.id.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def _resolve_supplier(
    session: AsyncSession, *, supplier_id: int | None, item_ids: list[int]
) -> Supplier:
    if supplier_id is not None:
        supplier = await session.get(Supplier, supplier_id)
        if supplier is None or supplier.status != STATUS_ENABLED:
            raise BadRequestError("供应商不存在或已停用")
        return supplier

    supplier = await _recent_supplier_of(session, item_ids)
    if supplier is not None:
        return supplier

    first = (
        await session.execute(
            select(Supplier).where(Supplier.status == STATUS_ENABLED).order_by(Supplier.id).limit(1)
        )
    ).scalar_one_or_none()
    if first is None:
        raise BadRequestError("没有可用供应商，无法生成草稿")
    return first


async def build_purchase_plan(
    session: AsyncSession,
    principal: Principal,
    *,
    lines: list[dict[str, Any]],
    supplier_id: int | None = None,
    reason: str | None = None,
) -> PurchasePlan:
    """把"想买什么"变成一份带依据的采购建议。金额一律服务端算。"""
    if not lines:
        raise BadRequestError("草稿至少要有一行明细")

    items: list[dict[str, Any]] = []
    snapshot_items: dict[str, Any] = {}
    total = Decimal("0")
    seen: set[int] = set()

    for index, line in enumerate(lines, start=1):
        raw_qty = line.get("qty")
        try:
            qty = Decimal(str(raw_qty))
        except Exception as exc:
            raise BadRequestError(f"第 {index} 行数量不合法：{raw_qty}") from exc
        if qty <= 0:
            raise BadRequestError(f"第 {index} 行数量必须大于 0")

        item = await _resolve_item(
            session, item_id=line.get("item_id"), item_code=line.get("item_code")
        )
        if item.id in seen:
            raise BadRequestError(f"物料重复：{item.code}")
        seen.add(item.id)

        unit_price = (
            Decimal(str(line["unit_price"]))
            if line.get("unit_price") is not None
            else Decimal(item.purchase_price)
        )
        amount = line_amount(qty, unit_price)
        total += amount
        items.append(
            {
                "item_id": item.id,
                "item_code": item.code,
                "item_name": item.name,
                "unit": item.unit,
                "qty": str(qty),
                "unit_price": str(unit_price),
                "amount": str(amount),
            }
        )
        snapshot_items[str(item.id)] = {
            "code": item.code,
            "stock_num": str(item.stock_num),
            "safety_stock": str(item.safety_stock),
            "purchase_price": str(item.purchase_price),
            "status": item.status,
        }

    supplier = await _resolve_supplier(
        session, supplier_id=supplier_id, item_ids=[int(i) for i in snapshot_items]
    )

    payload: dict[str, Any] = {
        "supplier_id": supplier.id,
        "supplier_name": supplier.name,
        "dept_id": principal.dept_id,
        "reason": reason or "AI 建议补货",
        "items": items,
        "total_amount": str(money(total)),
    }
    snapshot: dict[str, Any] = {
        "taken_at": datetime.now(UTC).isoformat(),
        "items": snapshot_items,
        "supplier": {
            "id": supplier.id,
            "name": supplier.name,
            "credit_days": supplier.credit_days,
            "status": supplier.status,
        },
    }
    return PurchasePlan(payload=payload, snapshot=snapshot, total=money(total))


# ------------------------------------------------------------------ diff 与依据


def diff_payload(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    """字段级 diff。**只回答"哪里变了"，不做业务判断。**"""
    changes: list[dict[str, Any]] = []

    for field in ("supplier_id", "dept_id", "reason", "total_amount"):
        if old.get(field) != new.get(field):
            changes.append(
                {
                    "path": field,
                    "before": old.get(field),
                    "after": new.get(field),
                    "kind": "changed",
                }
            )

    old_items = {str(row["item_id"]): row for row in old.get("items") or []}
    new_items = {str(row["item_id"]): row for row in new.get("items") or []}

    for key in new_items.keys() - old_items.keys():
        row = new_items[key]
        changes.append(
            {
                "path": f"items[{row.get('item_code')}]",
                "before": None,
                "after": f"{row.get('qty')} × {row.get('unit_price')}",
                "kind": "added",
            }
        )
    for key in old_items.keys() - new_items.keys():
        row = old_items[key]
        changes.append(
            {
                "path": f"items[{row.get('item_code')}]",
                "before": f"{row.get('qty')} × {row.get('unit_price')}",
                "after": None,
                "kind": "removed",
            }
        )
    for key in old_items.keys() & new_items.keys():
        before, after = old_items[key], new_items[key]
        label = after.get("item_code") or before.get("item_code")
        for field in ("qty", "unit_price", "amount"):
            if before.get(field) != after.get(field):
                changes.append(
                    {
                        "path": f"items[{label}].{field}",
                        "before": before.get(field),
                        "after": after.get(field),
                        "kind": "changed",
                    }
                )
    return changes


def basis_of(payload: dict[str, Any], snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """依据：每条都能点回具体的表与字段，不是"模型觉得"。"""
    basis: list[dict[str, Any]] = []
    for item in payload.get("items") or []:
        snap = (snapshot.get("items") or {}).get(str(item.get("item_id"))) or {}
        if not snap:
            continue
        basis.append(
            {
                "type": "stock",
                "ref": f"md_item#{item.get('item_id')}",
                "label": (
                    f"{snap.get('code')} 生成时库存 {snap.get('stock_num')}，"
                    f"安全线 {snap.get('safety_stock')}"
                ),
            }
        )
        basis.append(
            {
                "type": "price",
                "ref": f"md_item#{item.get('item_id')}.purchase_price",
                "label": f"{snap.get('code')} 采购价 {snap.get('purchase_price')}",
            }
        )
    supplier = snapshot.get("supplier") or {}
    if supplier:
        basis.append(
            {
                "type": "supplier",
                "ref": f"md_supplier#{supplier.get('id')}",
                "label": f"{supplier.get('name')}，账期 {supplier.get('credit_days')} 天",
            }
        )
    return basis


# ------------------------------------------------------------------ 落库


async def create_draft(
    session: AsyncSession,
    *,
    action_id: int,
    principal: Principal,
    plan: PurchasePlan,
    ttl_hours: int = DEFAULT_TTL_HOURS,
) -> AiDraft:
    draft = AiDraft(
        action_id=action_id,
        draft_type=DRAFT_TYPE_PURCHASE_REQUEST,
        version=0,
        status=DRAFT_PENDING,
        payload=plan.payload,
        source_snapshot=plan.snapshot,
        base_entity_version=0,
        expires_at=datetime.now(UTC) + timedelta(hours=ttl_hours),
        amount_hint=plan.total,
    )
    session.add(draft)
    await session.commit()
    await session.refresh(draft)
    return draft


async def revise_draft(
    session: AsyncSession,
    *,
    draft: AiDraft,
    plan: PurchasePlan,
    ttl_hours: int = DEFAULT_TTL_HOURS,
) -> AiDraft:
    """改草稿：version+1、依据重拍、有效期刷新。已确认/已撤销的不能再改。"""
    if draft.status not in (DRAFT_PENDING, DRAFT_STALE):
        raise ConflictError(f"草稿状态为 {draft.status}，不能再修改")
    draft.payload = plan.payload
    draft.source_snapshot = plan.snapshot
    draft.amount_hint = plan.total
    draft.version += 1
    draft.status = DRAFT_PENDING
    draft.expires_at = datetime.now(UTC) + timedelta(hours=ttl_hours)
    await session.commit()
    await session.refresh(draft)
    return draft


async def get_draft(session: AsyncSession, draft_id: int) -> tuple[AiDraft, AiAction]:
    draft = await session.get(AiDraft, draft_id)
    if draft is None:
        raise NotFoundError("草稿不存在")
    action = await session.get(AiAction, draft.action_id)
    if action is None:
        raise NotFoundError("草稿来源动作不存在")
    return draft, action


def assert_owner(principal: Principal, action: AiAction) -> None:
    if action.user_id != principal.user_id and not principal.is_super:
        raise ForbiddenError("只能操作自己生成的草稿")


async def check_stale(session: AsyncSession, draft: AiDraft) -> list[dict[str, Any]]:
    """把快照和现在的库比一遍，返回变化项。空列表表示依据没变。"""
    changes: list[dict[str, Any]] = []
    snapshot_items = (draft.source_snapshot or {}).get("items") or {}
    for item_id_str, snap in snapshot_items.items():
        item = await session.get(Item, int(item_id_str))
        if item is None:
            changes.append(
                {"field": f"items[{snap.get('code')}]", "before": "存在", "after": "已删除"}
            )
            continue
        for field, current in (
            ("stock_num", str(item.stock_num)),
            ("purchase_price", str(item.purchase_price)),
            ("status", item.status),
        ):
            if str(snap.get(field)) != str(current):
                changes.append(
                    {
                        "field": f"{snap.get('code')}.{field}",
                        "before": snap.get(field),
                        "after": current,
                    }
                )
    supplier_snap = (draft.source_snapshot or {}).get("supplier") or {}
    if supplier_snap:
        supplier = await session.get(Supplier, int(supplier_snap["id"]))
        if supplier is None:
            changes.append(
                {"field": "supplier", "before": supplier_snap.get("name"), "after": "已删除"}
            )
        elif supplier.status != STATUS_ENABLED:
            changes.append(
                {
                    "field": "supplier.status",
                    "before": supplier_snap.get("status"),
                    "after": supplier.status,
                }
            )
    return changes


async def confirm_draft(
    session: AsyncSession, principal: Principal, *, draft_id: int, version: int
) -> tuple[AiDraft, PurchaseRequest]:
    """人点"确认"→ 生成采购申请**草稿**。不提交审批，那是另一步人工动作。"""
    draft = (
        await session.execute(select(AiDraft).where(AiDraft.id == draft_id).with_for_update())
    ).scalar_one_or_none()
    if draft is None:
        raise NotFoundError("草稿不存在")

    action = await session.get(AiAction, draft.action_id)
    if action is None:
        raise NotFoundError("草稿来源动作不存在")
    assert_owner(principal, action)

    # 幂等：已经确认过就返回同一张单，不报错也不重复生成
    if draft.status == DRAFT_CONFIRMED:
        existing = (
            await session.execute(
                select(PurchaseRequest).where(PurchaseRequest.source_draft_id == draft.id)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return draft, existing
        raise ConflictError("草稿已确认，但找不到对应单据，请人工核对")

    if draft.status != DRAFT_PENDING:
        raise ConflictError(f"草稿状态为 {draft.status}，不能确认")

    if draft.version != version:
        raise ConflictError(
            f"草稿已变化（当前版本 {draft.version}，你提交的是 {version}），请刷新后重试"
        )

    now = datetime.now(UTC)
    if draft.expires_at is not None and draft.expires_at <= now:
        draft.status = DRAFT_EXPIRED
        await session.commit()
        raise ConflictError("草稿已过期，请让 AI 重新生成")

    # 确认前重验：权限、数据范围、账号状态（此刻可能已被改）
    principal.require_menu(Menu.PURCHASE_REQUEST)
    payload = draft.payload or {}
    if not ensure_visible(
        principal,
        dept_id=payload.get("dept_id") if isinstance(payload.get("dept_id"), int) else None,
        owner_id=action.user_id,
    ):
        raise ForbiddenError("没有权限确认该部门的数据")

    changes = await check_stale(session, draft)
    if changes:
        draft.status = DRAFT_STALE
        await session.commit()
        detail = "；".join(f"{c['field']} 由 {c['before']} 变为 {c['after']}" for c in changes[:3])
        raise ConflictError(f"草稿依据已变化（{detail}），请让 AI 重新生成后再确认")

    supplier = await session.get(Supplier, int(payload["supplier_id"]))
    if supplier is None or supplier.status != STATUS_ENABLED:
        raise ConflictError("供应商已停用，请重新生成草稿")

    # 金额**重新算**：不采信草稿里存的 amount/total，只采信 qty 与 unit_price
    items: list[PurchaseRequestItem] = []
    total = Decimal("0")
    for line_no, row in enumerate(payload.get("items") or [], start=1):
        qty = Decimal(str(row["qty"]))
        unit_price = Decimal(str(row["unit_price"]))
        amount = line_amount(qty, unit_price)
        total += amount
        items.append(
            PurchaseRequestItem(
                item_id=int(row["item_id"]),
                line_no=line_no,
                qty=qty,
                unit_price=unit_price,
                amount=amount,
            )
        )
    total = money(total)
    threshold = await approval_threshold(session)

    request = PurchaseRequest(
        no=await next_no(session, "pr"),
        dept_id=(
            payload.get("dept_id") if isinstance(payload.get("dept_id"), int) else principal.dept_id
        ),
        applicant_id=principal.user_id,
        supplier_id=supplier.id,
        approval_status=APPROVAL_DRAFT,
        receipt_status=RECEIPT_STATUS_NONE,
        total_amount=total,
        need_second_level=total > threshold,
        source_draft_id=draft.id,
        reason=str(payload.get("reason") or "")[:255] or None,
        version=0,
    )
    session.add(request)
    await session.flush()
    for item in items:
        item.request_id = request.id
        session.add(item)

    draft.status = DRAFT_CONFIRMED
    draft.confirmed_by = principal.user_id
    draft.confirmed_at = now
    action.review_status = REVIEW_CONFIRMED
    action.confirmed_by = principal.user_id
    action.confirmed_at = now

    try:
        await session.commit()
    except IntegrityError as exc:
        # source_draft_id 上的部分唯一索引：同一草稿只能生成一张单
        await session.rollback()
        raise ConflictError("该草稿已生成过单据（并发冲突），请刷新查看") from exc

    await session.refresh(request)
    await session.refresh(draft)
    return draft, request


async def reject_draft(
    session: AsyncSession, principal: Principal, *, draft_id: int, comment: str | None
) -> AiDraft:
    draft, action = await get_draft(session, draft_id)
    assert_owner(principal, action)
    if draft.status != DRAFT_PENDING:
        raise ConflictError(f"草稿状态为 {draft.status}，不能驳回")
    draft.status = DRAFT_REJECTED
    draft.remark = comment
    action.review_status = REVIEW_REJECTED
    action.confirmed_by = principal.user_id
    action.confirmed_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(draft)
    return draft


def _scope(stmt: Select[Any], principal: Principal) -> Select[Any]:
    # 草稿没有自己的部门，归属看生成它的动作（谁问的、问的是哪个部门）
    if principal.is_super:
        return stmt
    return stmt.join(AiAction, AiDraft.action_id == AiAction.id).where(
        AiAction.user_id == principal.user_id
    )


async def list_drafts(
    session: AsyncSession,
    principal: Principal,
    *,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[AiDraft], int]:
    stmt = _scope(select(AiDraft), principal)
    if status:
        stmt = stmt.where(AiDraft.status == status)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        (
            await session.execute(
                stmt.order_by(AiDraft.id.desc()).offset((page - 1) * page_size).limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), int(total or 0)


def draft_to_out(draft: AiDraft) -> dict[str, Any]:
    payload = draft.payload or {}
    snapshot = draft.source_snapshot or {}
    return {
        "id": draft.id,
        "action_id": draft.action_id,
        "draft_type": draft.draft_type,
        "status": draft.status,
        "version": draft.version,
        "payload": payload,
        "amount_hint": str(draft.amount_hint) if draft.amount_hint is not None else None,
        "expires_at": draft.expires_at.isoformat() if draft.expires_at else None,
        "basis": basis_of(payload, snapshot),
        "snapshot_taken_at": snapshot.get("taken_at"),
        "confirmed_by": draft.confirmed_by,
        "confirmed_at": draft.confirmed_at.isoformat() if draft.confirmed_at else None,
        "remark": draft.remark,
        "created_at": draft.created_at.isoformat() if draft.created_at else None,
    }


async def changes_of_draft(session: AsyncSession, draft_id: int) -> list[list[dict[str, Any]]]:
    """这份草稿每次修改产生的字段级变更（按时间顺序）。

    用 JSONB 取值过滤而不是把整本台账捞出来在内存里筛——台账会一直涨。
    """
    stmt = (
        select(AiAction)
        .where(
            AiAction.tool_name == "revise_draft",
            AiAction.result["draft_id"].as_integer() == draft_id,
        )
        .order_by(AiAction.id)
    )
    rows = (await session.execute(stmt)).scalars().all()
    result: list[list[dict[str, Any]]] = []
    for row in rows:
        changes = (row.result or {}).get("changes")
        if isinstance(changes, list):
            result.append([c for c in changes if isinstance(c, dict)])
    return result
