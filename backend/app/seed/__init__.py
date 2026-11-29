"""种子数据（plan §9.3 的最小版）。

可重复执行：已存在的记录跳过，不会重复插入，也不会覆盖被改过的数据。
演示账号统一口令见 `DEMO_PASSWORD`，**只用于本地与演示环境**。

跑法：
    cd backend
    uv run python -m app.seed
"""

from __future__ import annotations

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import join_list
from app.core.logging import get_logger, setup_logging
from app.core.menus import ALL_MENU_CODES, Menu
from app.core.security import hash_password
from app.models.base import DATA_SCOPE_ALL, DATA_SCOPE_DEPT, DATA_SCOPE_SELF
from app.models.org import Department, Enterprise, Role, User

logger = get_logger(__name__)

DEMO_PASSWORD = "Eaw@2026demo"

ENTERPRISE_NAME = "演示制造有限公司"


async def _ensure_enterprise(session: AsyncSession) -> Enterprise:
    enterprise = await session.get(Enterprise, 1)
    if enterprise is None:
        enterprise = Enterprise(
            id=1,
            name=ENTERPRISE_NAME,
            short_name="演示制造",
            contact_name="张总",
            contact_phone="13800000000",
            address="浙江省杭州市余杭区演示路 1 号",
            remark="单租户演示企业，id 恒为 1",
        )
        session.add(enterprise)
        await session.flush()
    return enterprise


async def _ensure_dept(
    session: AsyncSession, *, code: str, name: str, sort_order: int
) -> Department:
    result = await session.execute(select(Department).where(Department.code == code))
    dept = result.scalar_one_or_none()
    if dept is None:
        dept = Department(name=name, code=code, sort_order=sort_order)
        session.add(dept)
        await session.flush()
    return dept


async def _ensure_role(
    session: AsyncSession,
    *,
    code: str,
    name: str,
    menu_codes: list[str],
    data_scope: int,
) -> Role:
    result = await session.execute(select(Role).where(Role.code == code))
    role = result.scalar_one_or_none()
    if role is None:
        role = Role(
            name=name,
            code=code,
            menu_codes=join_list(menu_codes),
            data_scope=data_scope,
            is_builtin=True,
        )
        session.add(role)
        await session.flush()
    return role


async def _ensure_user(
    session: AsyncSession,
    *,
    username: str,
    real_name: str,
    dept_id: int | None,
    role_ids: list[int],
    is_super: bool = False,
) -> User:
    result = await session.execute(select(User).where(User.username == username))
    user = result.scalar_one_or_none()
    if user is None:
        user = User(
            username=username,
            password_hash=hash_password(DEMO_PASSWORD),
            real_name=real_name,
            dept_id=dept_id,
            role_ids=join_list(role_ids),
            is_super=is_super,
        )
        session.add(user)
        await session.flush()
    return user


async def seed_demo_data(session: AsyncSession) -> dict[str, int]:
    """写入演示数据，返回各表新增情况（用于日志与测试断言）。"""
    await _ensure_enterprise(session)

    dept_gm = await _ensure_dept(session, code="GM", name="总经办", sort_order=10)
    dept_buy = await _ensure_dept(session, code="BUY", name="采购部", sort_order=20)
    dept_sale = await _ensure_dept(session, code="SALE", name="销售部", sort_order=30)
    dept_wh = await _ensure_dept(session, code="WH", name="仓储部", sort_order=40)

    role_admin = await _ensure_role(
        session,
        code="admin",
        name="管理员",
        menu_codes=list(ALL_MENU_CODES),
        data_scope=DATA_SCOPE_ALL,
    )
    role_buyer = await _ensure_role(
        session,
        code="purchase",
        name="采购",
        menu_codes=[
            Menu.TODO,
            Menu.ITEM,
            Menu.SUPPLIER,
            Menu.PURCHASE_REQUEST,
            Menu.PURCHASE_APPROVE,
            Menu.STOCK,
        ],
        data_scope=DATA_SCOPE_DEPT,
    )
    role_sales = await _ensure_role(
        session,
        code="sales",
        name="销售",
        menu_codes=[Menu.TODO],
        data_scope=DATA_SCOPE_SELF,
    )
    role_wh = await _ensure_role(
        session,
        code="warehouse",
        name="仓管",
        menu_codes=[Menu.TODO, Menu.ITEM, Menu.STOCK],
        data_scope=DATA_SCOPE_DEPT,
    )

    await _ensure_user(
        session,
        username="admin",
        real_name="系统管理员",
        dept_id=dept_gm.id,
        role_ids=[role_admin.id],
        is_super=True,
    )
    await _ensure_user(
        session,
        username="buyer01",
        real_name="李采购",
        dept_id=dept_buy.id,
        role_ids=[role_buyer.id],
    )
    await _ensure_user(
        session,
        username="sales01",
        real_name="王销售",
        dept_id=dept_sale.id,
        role_ids=[role_sales.id],
    )
    await _ensure_user(
        session,
        username="wh01",
        real_name="赵仓管",
        dept_id=dept_wh.id,
        role_ids=[role_wh.id],
    )

    await session.commit()
    logger.info("种子数据写入完成")
    return {"depts": 4, "roles": 4, "users": 4}


async def main() -> None:
    from app.core.config import get_settings
    from app.core.db import dispose_engine, session_scope

    setup_logging(get_settings().log_level)
    async with session_scope() as session:
        await seed_demo_data(session)
    await dispose_engine()
    print(f"完成。演示口令：{DEMO_PASSWORD}")


if __name__ == "__main__":
    asyncio.run(main())
