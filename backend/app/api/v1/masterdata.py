"""主数据接口：供应商、物料。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.deps import require_menu
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.schemas.common import PageResult
from app.schemas.purchase import (
    ItemIn,
    ItemOut,
    ItemUpdate,
    SupplierIn,
    SupplierOut,
    SupplierUpdate,
)
from app.services import catalog

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SupplierAccess = Annotated[Principal, Depends(require_menu(Menu.SUPPLIER))]
ItemAccess = Annotated[Principal, Depends(require_menu(Menu.ITEM))]


@router.get("/suppliers", response_model=ApiEnvelope, summary="供应商列表")
async def list_suppliers(
    principal: SupplierAccess,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    rows, total = await catalog.list_suppliers(session, page=page, page_size=page_size)
    return ok(
        PageResult[SupplierOut](
            items=[SupplierOut.model_validate(r) for r in rows],
            total=total,
            page=page,
            page_size=page_size,
        ).model_dump()
    )


@router.post("/suppliers", response_model=ApiEnvelope, summary="新建供应商")
async def create_supplier(
    payload: SupplierIn, principal: SupplierAccess, session: SessionDep
) -> ApiEnvelope:
    supplier = await catalog.create_supplier(session, payload)
    return ok(SupplierOut.model_validate(supplier).model_dump())


@router.put("/suppliers/{supplier_id}", response_model=ApiEnvelope, summary="修改供应商")
async def update_supplier(
    supplier_id: int, payload: SupplierUpdate, principal: SupplierAccess, session: SessionDep
) -> ApiEnvelope:
    supplier = await catalog.update_supplier(session, supplier_id, payload)
    return ok(SupplierOut.model_validate(supplier).model_dump())


@router.get("/items", response_model=ApiEnvelope, summary="物料列表")
async def list_items(
    principal: ItemAccess,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    keyword: Annotated[str | None, Query(max_length=50)] = None,
    below_safety: Annotated[bool, Query()] = False,
) -> ApiEnvelope:
    rows, total = await catalog.list_items(
        session, keyword=keyword, below_safety=below_safety, page=page, page_size=page_size
    )
    return ok(
        PageResult[ItemOut](
            items=[ItemOut.model_validate(r) for r in rows],
            total=total,
            page=page,
            page_size=page_size,
        ).model_dump()
    )


@router.post("/items", response_model=ApiEnvelope, summary="新建物料")
async def create_item(payload: ItemIn, principal: ItemAccess, session: SessionDep) -> ApiEnvelope:
    item = await catalog.create_item(session, payload)
    return ok(ItemOut.model_validate(item).model_dump())


@router.get("/items/{item_id}", response_model=ApiEnvelope, summary="物料详情")
async def get_item(item_id: int, principal: ItemAccess, session: SessionDep) -> ApiEnvelope:
    item = await catalog.get_item(session, item_id)
    return ok(ItemOut.model_validate(item).model_dump())


@router.put("/items/{item_id}", response_model=ApiEnvelope, summary="修改物料")
async def update_item(
    item_id: int, payload: ItemUpdate, principal: ItemAccess, session: SessionDep
) -> ApiEnvelope:
    item = await catalog.update_item(session, item_id, payload)
    return ok(ItemOut.model_validate(item).model_dump())
