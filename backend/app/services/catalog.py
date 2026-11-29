"""主数据：供应商与物料。

物料库存只能由收货/撤销收货改（`services/receipt.py`），这里**不允许**直接写 `stock_num`。
盘点调整（`type=adjust`）留到有盘点页时再开，现在不开这个口子。
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError
from app.models.purchase import Item, Supplier
from app.schemas.purchase import ItemIn, ItemUpdate, SupplierIn, SupplierUpdate


async def list_suppliers(
    session: AsyncSession, *, page: int = 1, page_size: int = 20
) -> tuple[list[Supplier], int]:
    total = (await session.execute(select(func.count()).select_from(Supplier))).scalar_one()
    result = await session.execute(
        select(Supplier).order_by(Supplier.id).offset((page - 1) * page_size).limit(page_size)
    )
    return list(result.scalars().all()), int(total or 0)


async def create_supplier(session: AsyncSession, data: SupplierIn) -> Supplier:
    exists = await session.execute(select(Supplier.id).where(Supplier.code == data.code))
    if exists.scalar_one_or_none() is not None:
        raise ConflictError(f"供应商编码 {data.code} 已存在")
    supplier = Supplier(**data.model_dump())
    session.add(supplier)
    await session.commit()
    await session.refresh(supplier)
    return supplier


async def update_supplier(
    session: AsyncSession, supplier_id: int, data: SupplierUpdate
) -> Supplier:
    supplier = await session.get(Supplier, supplier_id)
    if supplier is None:
        raise NotFoundError("供应商不存在")
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(supplier, field, value)
    await session.commit()
    await session.refresh(supplier)
    return supplier


async def list_items(
    session: AsyncSession,
    *,
    keyword: str | None = None,
    below_safety: bool = False,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Item], int]:
    stmt = select(Item)
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(Item.name.like(like) | Item.code.like(like))
    if below_safety:
        stmt = stmt.where(Item.stock_num < Item.safety_stock)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    result = await session.execute(
        stmt.order_by(Item.id).offset((page - 1) * page_size).limit(page_size)
    )
    return list(result.scalars().all()), int(total or 0)


async def create_item(session: AsyncSession, data: ItemIn) -> Item:
    exists = await session.execute(select(Item.id).where(Item.code == data.code))
    if exists.scalar_one_or_none() is not None:
        raise ConflictError(f"物料编码 {data.code} 已存在")
    item = Item(**data.model_dump())
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


async def update_item(session: AsyncSession, item_id: int, data: ItemUpdate) -> Item:
    item = await session.get(Item, item_id)
    if item is None:
        raise NotFoundError("物料不存在")
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(item, field, value)
    await session.commit()
    await session.refresh(item)
    return item


async def get_item(session: AsyncSession, item_id: int) -> Item:
    item = await session.get(Item, item_id)
    if item is None:
        raise NotFoundError("物料不存在")
    return item
