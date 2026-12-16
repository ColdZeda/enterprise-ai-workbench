"""种子数据（plan §9.3 的最小版）。

可重复执行：已存在的记录跳过，不会重复插入，也不会覆盖被改过的数据。
演示账号统一口令见 `DEMO_PASSWORD`，**只用于本地与演示环境**。

跑法：
    cd backend
    uv run python -m app.seed
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import join_list
from app.core.logging import get_logger, setup_logging
from app.core.menus import ALL_MENU_CODES, Menu
from app.core.principal import Principal
from app.core.security import hash_password
from app.models.agent import (
    MODE_ADVANCED,
    MODE_SIMPLE,
    TPL_FOLLOW_REMIND,
    TPL_RISK_SCAN,
    TRIGGER_DAILY,
    AgentConfig,
    AgentTask,
)
from app.models.base import DATA_SCOPE_ALL, DATA_SCOPE_DEPT, DATA_SCOPE_SELF
from app.models.crm import CrmCustomer
from app.models.finance import Payable
from app.models.org import Department, Enterprise, Role, User
from app.models.partner import (
    PARTNER_BUSINESS,
    SETTLE_BY_ORDER,
    SETTLE_BY_PERFORMANCE,
    PartnerConfig,
    PartnerSettleRule,
)
from app.models.prod import WorkOrder
from app.models.purchase import Item, Supplier
from app.models.sales import ORDER_CONFIRMED, SalesOrder
from app.models.system import (
    GROUP_KB,
    GROUP_PURCHASE,
    GROUP_STOCK,
    GROUP_SYSTEM,
    VALUE_BOOL,
    VALUE_DECIMAL,
    VALUE_INT,
    VALUE_STR,
    SysConfig,
)
from app.schemas.purchase import RequestIn, RequestItemIn
from app.services.numbering import business_date

logger = get_logger(__name__)

DEMO_PASSWORD = "testtest"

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
    phone: str | None = None,
    email: str | None = None,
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
            phone=phone,
            email=email,
        )
        session.add(user)
        await session.flush()
    return user


async def seed_demo_data(session: AsyncSession, *, with_history: bool = True) -> dict[str, int]:
    """写入演示数据，返回各表新增情况（用于日志与测试断言）。

    `with_history=False` 只写组织与主数据，不造历史单据——
    组织/权限测试不需要两张收货单，跑了只是拖慢。
    """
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
            Menu.KB_DOC,
            Menu.KB_ASK,
        ],
        data_scope=DATA_SCOPE_DEPT,
    )
    role_sales = await _ensure_role(
        session,
        code="sales",
        name="销售",
        menu_codes=[
            Menu.TODO,
            Menu.CRM_CUSTOMER,
            Menu.CRM_PUBLIC,
            Menu.CRM_FOLLOW,
            Menu.CRM_DAILY,
            Menu.SO_ORDER,
            Menu.SO_REPORT,
            # sales01 同时是"业务合伙人"，所以给他业绩与结算两个 tab
            Menu.PARTNER_PERFORMANCE,
            Menu.PARTNER_SETTLE,
        ],
        data_scope=DATA_SCOPE_SELF,
    )
    role_wh = await _ensure_role(
        session,
        code="warehouse",
        name="仓管",
        menu_codes=[
            Menu.TODO,
            Menu.ITEM,
            Menu.STOCK,
            Menu.KB_ASK,
            Menu.SO_SHIP,
            # 完工入库和收货、出库一样是仓库动作
            Menu.PROD_WORKORDER,
        ],
        data_scope=DATA_SCOPE_DEPT,
    )

    await _ensure_user(
        session,
        username="admin",
        real_name="系统管理员",
        dept_id=dept_gm.id,
        role_ids=[role_admin.id],
        is_super=True,
        phone="13800000001",
        email="admin@example.com",
    )
    await _ensure_user(
        session,
        username="buyer01",
        real_name="李采购",
        dept_id=dept_buy.id,
        role_ids=[role_buyer.id],
        phone="13800000002",
        email="buyer01@example.com",
    )
    await _ensure_user(
        session,
        username="sales01",
        real_name="王销售",
        dept_id=dept_sale.id,
        role_ids=[role_sales.id],
        phone="13800000003",
        email="sales01@example.com",
    )
    await _ensure_user(
        session,
        username="wh01",
        real_name="赵仓管",
        dept_id=dept_wh.id,
        role_ids=[role_wh.id],
        phone="13800000004",
        email="wh01@example.com",
    )

    await session.commit()
    logger.info("组织数据写入完成")

    await _seed_catalog(session)
    await _seed_customers(session)
    await _seed_sales_order(session)
    await _seed_partner(session)
    await _seed_work_order(session)
    await _seed_agent_tasks(session)
    await _seed_agent_configs(session)
    await _seed_system(session)
    if not with_history:
        return {"depts": 4, "roles": 4, "users": 4}
    counts = await _seed_history(session, operator_id=1)
    return {"depts": 4, "roles": 4, "users": 4, **counts}


# ------------------------------------------------------------------ 主数据


_SUPPLIERS: list[dict[str, object]] = [
    {
        "code": "SUP-001",
        "name": "宁波恒达五金有限公司",
        "contact_name": "陈经理",
        "contact_phone": "13900000001",
        "address": "浙江省宁波市北仑区工业路 88 号",
        "credit_days": 30,
    },
    {
        "code": "SUP-002",
        "name": "苏州精工铜材有限公司",
        "contact_name": "刘经理",
        "contact_phone": "13900000002",
        "address": "江苏省苏州市吴中区经济开发区 12 号",
        "credit_days": 45,
    },
    {
        "code": "SUP-003",
        "name": "上海汇川机电设备有限公司",
        "contact_name": "周经理",
        "contact_phone": "13900000003",
        "address": "上海市嘉定区安亭镇曹安公路 3000 号",
        "credit_days": 15,
    },
]

# 8 个物料，其中 IT-002 / IT-003 的库存低于安全线（"待办中心"的异常区要有东西可显示）
_ITEMS: list[dict[str, object]] = [
    {
        "code": "IT-001",
        "name": "内六角螺丝 M6",
        "spec": "M6×20 不锈钢",
        "unit": "个",
        "category": "标准件",
        "stock_num": Decimal("500"),
        "safety_stock": Decimal("200"),
        "purchase_price": Decimal("0.3500"),
    },
    {
        "code": "IT-002",
        "name": "铝板 2mm",
        "spec": "6061-T6 1220×2440",
        "unit": "张",
        "category": "原材料",
        "stock_num": Decimal("80"),
        "safety_stock": Decimal("100"),
        "purchase_price": Decimal("215.0000"),
    },
    {
        "code": "IT-003",
        "name": "铜线 1.5mm²",
        "spec": "TU1 无氧铜",
        "unit": "米",
        "category": "原材料",
        "stock_num": Decimal("30"),
        "safety_stock": Decimal("50"),
        "purchase_price": Decimal("6.8000"),
    },
    {
        "code": "IT-004",
        "name": "深沟球轴承 6204",
        "spec": "ZZ 密封",
        "unit": "个",
        "category": "标准件",
        "stock_num": Decimal("120"),
        "safety_stock": Decimal("50"),
        "purchase_price": Decimal("12.5000"),
    },
    {
        "code": "IT-005",
        "name": "三相异步电机 1.5kW",
        "spec": "YE3-90L-4",
        "unit": "台",
        "category": "外购件",
        "stock_num": Decimal("12"),
        "safety_stock": Decimal("10"),
        "purchase_price": Decimal("680.0000"),
    },
    {
        "code": "IT-006",
        "name": "摆线针轮减速机",
        "spec": "BWD-1.5",
        "unit": "台",
        "category": "外购件",
        "stock_num": Decimal("6"),
        "safety_stock": Decimal("5"),
        "purchase_price": Decimal("980.0000"),
    },
    {
        "code": "IT-007",
        "name": "同步带",
        "spec": "HTD 8M-1200",
        "unit": "条",
        "category": "易耗品",
        "stock_num": Decimal("200"),
        "safety_stock": Decimal("100"),
        "purchase_price": Decimal("35.0000"),
    },
    {
        "code": "IT-008",
        "name": "锂基润滑脂",
        "spec": "3# 15kg 桶装",
        "unit": "桶",
        "category": "易耗品",
        "stock_num": Decimal("40"),
        "safety_stock": Decimal("20"),
        "purchase_price": Decimal("260.0000"),
    },
]


async def _seed_catalog(session: AsyncSession) -> None:
    for raw in _SUPPLIERS:
        exists = await session.execute(select(Supplier.id).where(Supplier.code == raw["code"]))
        if exists.scalar_one_or_none() is None:
            session.add(Supplier(**raw))
    for raw in _ITEMS:
        exists = await session.execute(select(Item.id).where(Item.code == raw["code"]))
        if exists.scalar_one_or_none() is None:
            session.add(Item(**raw))
    await session.commit()


# ------------------------------------------------------------------ CRM


def _crm_demo_customers(sales_user_id: int, sales_dept_id: int) -> list[dict[str, object]]:
    """四个客户，覆盖 CRM 的三个动线。

    `王销售` 手上两个：一个刚跟过，一个 40 天没动静——后者就是公海回收要收的对象，
    所以演示时"跑一次回收"看得到效果，不需要手改数据。
    """
    now = datetime.now(UTC)
    return [
        {
            "customer_name": "张伟",
            "company_name": "杭州明远机械有限公司",
            "phone": "13800000001",
            "grade": "A",
            "tags": "老客户,复购",
            "owner_user_id": sales_user_id,
            "dept_id": sales_dept_id,
            "is_public": False,
            "contact_time": now - timedelta(days=2),
            "last_follow_time": now - timedelta(days=2),
            "next_follow_time": now + timedelta(days=5),
            "remark": "年度框架协议已签，关注铜件价格波动",
        },
        {
            "customer_name": "李娜",
            "company_name": "宁波海翔贸易有限公司",
            "phone": "13800000002",
            "grade": "B",
            "tags": "待激活",
            "owner_user_id": sales_user_id,
            "dept_id": sales_dept_id,
            "is_public": False,
            "contact_time": now - timedelta(days=40),
            "last_follow_time": now - timedelta(days=40),
            "remark": "上次报价后就没回音，到期应自动回公海",
        },
        {
            "customer_name": "陈国强",
            "company_name": "苏州德昌精密制造",
            "phone": "13800000003",
            "grade": "C",
            "owner_user_id": None,
            "dept_id": None,
            "is_public": True,
            "remark": "展会线索，无人认领",
        },
        {
            "customer_name": "周敏",
            "company_name": "上海联启电子科技",
            "phone": "13800000004",
            "grade": "B",
            "owner_user_id": None,
            "dept_id": None,
            "is_public": True,
            "remark": "上一位销售离职，客户已释放",
        },
    ]


async def _seed_customers(session: AsyncSession) -> None:
    sales = (
        await session.execute(select(User).where(User.username == "sales01"))
    ).scalar_one_or_none()
    if sales is None:
        return
    for raw in _crm_demo_customers(sales.id, sales.dept_id or 0):
        exists = await session.execute(
            select(CrmCustomer.id).where(CrmCustomer.phone == raw["phone"])
        )
        if exists.scalar_one_or_none() is None:
            session.add(CrmCustomer(**raw))
    await session.commit()


async def _seed_sales_order(session: AsyncSession) -> None:
    """一张已确认的销售单，留给"仓管出库"这条动线。

    走真实服务建单（金额与单号都由服务端算），再把状态置成「已确认」——
    这样演示时用 `wh01` 登录就能直接点出库。
    """
    existing = (await session.execute(select(func.count()).select_from(SalesOrder))).scalar_one()
    if existing:
        return
    customer = (
        await session.execute(select(CrmCustomer).where(CrmCustomer.phone == "13800000001"))
    ).scalar_one_or_none()
    sales = (
        await session.execute(select(User).where(User.username == "sales01"))
    ).scalar_one_or_none()
    wanted = ("IT-001", "IT-002")
    items = {
        row.code: row
        for row in (await session.execute(select(Item).where(Item.code.in_(wanted)))).scalars()
    }
    if customer is None or sales is None or len(items) < len(wanted):
        return

    # 延迟导入：seed 被 services 反向引用会形成循环
    from app.services.sales import create_order

    principal = Principal(
        user_id=sales.id,
        username="sales01",
        real_name=sales.real_name,
        dept_id=sales.dept_id,
        is_super=False,
        data_scope=DATA_SCOPE_SELF,
    )

    def _sale_price(code: str) -> Decimal:
        # 演示价 = 采购价 × 2，写死在种子里，不要当成业务规则
        return (items[code].purchase_price * 2).quantize(Decimal("0.01"))

    order = await create_order(
        session,
        principal,
        customer_id=customer.id,
        raw_items=[
            {"item_id": items[code].id, "qty": qty, "unit_price": _sale_price(code)}
            for code, qty in (("IT-001", Decimal("10")), ("IT-002", Decimal("5")))
        ],
        remark="演示单：已确认，等仓管出库",
    )
    order.status = ORDER_CONFIRMED
    await session.commit()


# ------------------------------------------------------------------ 3C：合伙人 / 工单 / 智能体


async def _seed_partner(session: AsyncSession) -> None:
    """把 `sales01` 标成业务合伙人，并给他配两条分利规则。

    `menu_codes` 故意留空、`data_scope` 故意是最小档：
    **不能靠种子改权限**，否则"给某人加合伙人配置就多出菜单"这条行为就验不出来了。
    """
    sales = (
        await session.execute(select(User).where(User.username == "sales01"))
    ).scalar_one_or_none()
    if sales is None:
        return

    exists = (
        await session.execute(select(PartnerConfig.id).where(PartnerConfig.user_id == sales.id))
    ).scalar_one_or_none()
    if exists is None:
        session.add(
            PartnerConfig(
                user_id=sales.id,
                partner_type=PARTNER_BUSINESS,
                data_scope=DATA_SCOPE_SELF,
                menu_codes="",
                default_ratio=Decimal("5.00"),
                enable=1,
                remark="演示：销售即业务合伙人，按订单 5% 分成",
            )
        )
        sales.is_partner = True

    rules = {
        SETTLE_BY_ORDER: Decimal("5.00"),
        SETTLE_BY_PERFORMANCE: Decimal("10.00"),
    }
    for settle_type, ratio in rules.items():
        found = (
            await session.execute(
                select(PartnerSettleRule.id).where(
                    PartnerSettleRule.user_id == sales.id,
                    PartnerSettleRule.settle_type == settle_type,
                )
            )
        ).scalar_one_or_none()
        if found is None:
            session.add(
                PartnerSettleRule(
                    user_id=sales.id,
                    settle_type=settle_type,
                    ratio=ratio,
                    settle_condition=None,
                    enable=1,
                )
            )
    await session.commit()


async def _seed_work_order(session: AsyncSession) -> None:
    """一张待完工的工单，归属 `wh01`（仓储部），留给"完工入库"这条动线。

    归属人必须是仓管：数据范围按部门收口，挂在 admin 名下的话 `wh01` 根本看不到。
    """
    existing = (await session.execute(select(func.count()).select_from(WorkOrder))).scalar_one()
    if existing:
        return
    warehouse = (
        await session.execute(select(User).where(User.username == "wh01"))
    ).scalar_one_or_none()
    item = (await session.execute(select(Item).where(Item.code == "IT-005"))).scalar_one_or_none()
    if warehouse is None or item is None:
        return

    # 延迟导入：seed 被 services 反向引用会形成循环
    from app.services.prod import create_work_order

    principal = Principal(
        user_id=warehouse.id,
        username="wh01",
        real_name=warehouse.real_name,
        dept_id=warehouse.dept_id,
        is_super=False,
        data_scope=DATA_SCOPE_DEPT,
    )
    await create_work_order(
        session,
        principal,
        item_id=item.id,
        produce_num=Decimal("5"),
        plan_finish_date=business_date(),
        remark="演示单：等仓库点完工入库",
    )
    await session.commit()


async def _seed_agent_tasks(session: AsyncSession) -> None:
    existing = (await session.execute(select(func.count()).select_from(AgentTask))).scalar_one()
    if existing:
        return
    session.add_all(
        [
            AgentTask(
                agent_name="每日经营风险巡检",
                template_key=TPL_RISK_SCAN,
                trigger_type=TRIGGER_DAILY,
                daily_at=time(8, 0),
                biz_prompt="指出今天最该先处理的三件事，并说明理由。",
                enable=1,
                created_by=1,
            ),
            AgentTask(
                agent_name="客户跟进提醒",
                template_key=TPL_FOLLOW_REMIND,
                trigger_type=TRIGGER_DAILY,
                daily_at=time(9, 0),
                biz_prompt="提醒销售今天该跟进哪些客户，按紧急程度排序。",
                enable=1,
                created_by=1,
            ),
        ]
    )
    await session.commit()


# ------------------------------------------------------------------ 历史单据


def _system_principal(user_id: int) -> Principal:
    """种子数据里的"操作人"。

    收货走的是 `post_receipt`，它会校验操作人对该申请的数据可见性；
    演示数据里统一用超管身份入账，免得为了造数据再造跨部门的假账号。
    """
    return Principal(
        user_id=user_id,
        username="admin",
        real_name="系统管理员",
        dept_id=1,
        is_super=True,
        data_scope=DATA_SCOPE_ALL,
        menu_codes=frozenset(ALL_MENU_CODES),
    )


async def _seed_history(session: AsyncSession, *, operator_id: int) -> dict[str, int]:
    """用**真实业务服务**造两张历史单，而不是手写 INSERT。

    手写 INSERT 的种子数据迟早和业务逻辑跑偏（比如金额算错、流水没写、应付漏建）。
    走服务层意味着：种子跑通了，说明收货事务本身是通的。
    """
    if (await session.execute(select(func.count()).select_from(Supplier))).scalar_one() == 0:
        return {"suppliers": 0, "items": 0}

    existing = (await session.execute(select(func.count()).select_from(Payable))).scalar_one()
    if existing:
        return {"suppliers": len(_SUPPLIERS), "items": len(_ITEMS)}

    # 延迟导入：seed 被 services 反向引用会形成循环
    from app.services.purchase import approve_request, create_request, submit_request
    from app.services.receipt import post_receipt

    principal = _system_principal(operator_id)
    suppliers = {s.code: s.id for s in (await session.execute(select(Supplier))).scalars().all()}
    items = {i.code: i for i in (await session.execute(select(Item))).scalars().all()}

    # 第一单：2 行明细
    first = await create_request(
        session,
        principal,
        RequestIn(
            supplier_id=suppliers["SUP-001"],
            dept_id=2,
            reason="常备料补库",
            items=[
                # 10 张：收完 IT-002 变 90，仍低于安全线 100 —— 演示"低库存告警"要有 2 条
                RequestItemIn(item_id=items["IT-002"].id, qty=Decimal("10")),
                RequestItemIn(item_id=items["IT-004"].id, qty=Decimal("10")),
            ],
        ),
    )
    await submit_request(session, principal, first.id, first.version)
    await approve_request(session, principal, first.id, first.version, "同意")
    first_receipt = await post_receipt(session, principal, first.id)

    # 第二单：3 行明细（合计正好 5 条库存流水）
    second = await create_request(
        session,
        principal,
        RequestIn(
            supplier_id=suppliers["SUP-002"],
            dept_id=2,
            reason="季度备料",
            items=[
                RequestItemIn(item_id=items["IT-001"].id, qty=Decimal("100")),
                RequestItemIn(item_id=items["IT-003"].id, qty=Decimal("15")),
                RequestItemIn(item_id=items["IT-007"].id, qty=Decimal("50")),
            ],
        ),
    )
    await submit_request(session, principal, second.id, second.version)
    await approve_request(session, principal, second.id, second.version, "同意")
    await post_receipt(session, principal, second.id)

    # 把第一单的应付改成逾期：演示"待办中心/应付逾期"要有一条真实数据
    payable = (
        await session.execute(select(Payable).where(Payable.source_receipt_id == first_receipt.id))
    ).scalar_one()
    payable.due_date = date.today() - timedelta(days=5)
    payable.remark = "演示数据：已逾期 5 天"
    await session.commit()

    logger.info("历史单据写入完成（2 单 / 5 条流水 / 2 张应付，其中 1 张逾期）")
    return {"suppliers": len(_SUPPLIERS), "items": len(_ITEMS), "requests": 2}


async def _seed_agent_configs(session: AsyncSession) -> None:
    """两份智能体搭建样例：一份简易、一份高级固定链。

    特意选**能真跑出结果**的步骤（低库存物料 / 历史价 / 供应商），
    演示时点"试跑"立刻有东西看，不用先造数据。
    """
    rows: list[dict[str, object]] = [
        {
            "code": "stock-report",
            "name": "库存周报助手",
            "mode": MODE_SIMPLE,
            "instruction": (
                "你是仓储部的库存助理。根据系统查到的库存与在途申请结果，"
                "用 2–3 句中文指出哪些物料该补货、还有哪些申请在等审批。"
                "只能使用给出的数据，不要编造数字。"
            ),
            "tools": ["query_stock", "query_pending_requests"],
            "chain": [],
            "remark": "简易形态：勾两个只读工具，模型只负责把结果写成一段话",
        },
        {
            "code": "replenish-check",
            "name": "补货三查",
            "mode": MODE_ADVANCED,
            "instruction": (
                "根据系统查到的结果，用三句话给出补货建议：先补哪个物料、"
                "参考历史价定多少、找哪家供应商（含账期）。只能使用给出的数据。"
            ),
            "chain": [
                {"tool": "query_stock", "args": {"below_safety": True}},
                {"tool": "query_price_history", "args": {"item_code": "IT-002"}},
                {"tool": "query_supplier", "args": {}},
            ],
            "remark": "高级形态：固定链三步，**没有分支**，失败就停",
        },
    ]
    inserted = 0
    for raw in rows:
        code = str(raw["code"])
        exists = await session.execute(select(AgentConfig.id).where(AgentConfig.code == code))
        if exists.first() is not None:
            continue
        session.add(AgentConfig(**raw))
        inserted += 1
    if inserted:
        await session.commit()
        logger.info("智能体配置写入 %s 条", inserted)


async def _seed_system(session: AsyncSession) -> None:
    """系统参数种子。

    **只种两种键**：真的被代码读的，和明确标了"预留"的。
    种一堆"看起来有用"的键，等到要改配置时才发现改了没反应——那是另一种假实现。

    已接入的：
    - `purchase.approval_threshold` → `services/purchase.py` 与 `services/draft.py`（新单生效）
    - `demo.banner` → `/settings/banner` 接口（工作台横幅，刷新即可见）
    - `kb.embed_provider` / `kb.rerank_provider` / `kb.provider_fallback`
      → `kb/providers.py`（唯一解析点；**页面设置覆盖 `.env`**，见期四补丁 D-027）
    """
    rows: list[dict[str, object]] = [
        {
            "config_key": "purchase.approval_threshold",
            "name": "二级审批金额门槛",
            "config_value": "5000",
            "value_type": VALUE_DECIMAL,
            "group_code": GROUP_PURCHASE,
            "remark": "单据合计超过它会被标记「需二级审批」。改完下一张新单生效，老单不回改。",
        },
        {
            "config_key": "demo.banner",
            "name": "工作台横幅文案",
            "config_value": "",
            "value_type": VALUE_STR,
            "group_code": GROUP_SYSTEM,
            "remark": "留空则不显示。改完刷新工作台即可看到，用于演示「配置改了立刻生效」。",
        },
        {
            "config_key": "kb.embed_provider",
            "name": "向量档位",
            "config_value": "",
            "value_type": VALUE_STR,
            "group_code": GROUP_KB,
            "remark": (
                "空 = 不覆盖，用 .env 的 EAW_EMBED_PROVIDER；填 local / remote / off 即覆盖 .env。"
                "推荐在「检索档位」卡片里改，那里会显示当前生效值与降级原因。"
            ),
        },
        {
            "config_key": "kb.rerank_provider",
            "name": "精排档位",
            "config_value": "",
            "value_type": VALUE_STR,
            "group_code": GROUP_KB,
            "remark": (
                "空 = 不覆盖，用 .env 的 EAW_RERANK_PROVIDER；填 local / remote / off 即覆盖 .env。"
                "精排为 off 时问答不出结论（拿不到可信分数就拒答）。"
            ),
        },
        {
            "config_key": "kb.provider_fallback",
            "name": "本地不可用时自动退云端",
            "config_value": "true",
            "value_type": VALUE_BOOL,
            "group_code": GROUP_KB,
            "remark": "开：选了 local 但这台机器没装本地依赖时，自动退到 remote；"
            "关：直接退到 off（关键词检索）。两种情况都会在页面上写明原因。",
        },
        {
            "config_key": "kb.reject_threshold",
            "name": "知识库拒答阈值",
            "config_value": "0.5",
            "value_type": VALUE_DECIMAL,
            "group_code": GROUP_KB,
            "remark": "预留：4C 才接到检索链路上。现在改它没有反应，真正的阈值仍来自 .env。",
        },
        {
            "config_key": "stock.warn_ratio",
            "name": "库存预警系数",
            "config_value": "1.0",
            "value_type": VALUE_DECIMAL,
            "group_code": GROUP_STOCK,
            "remark": "库存低于「安全库存 × 系数」时进预警台账（4C 已接通，改完下一次扫描生效）。",
        },
        {
            "config_key": "system.list_page_size",
            "name": "列表默认分页大小",
            "config_value": "20",
            "value_type": VALUE_INT,
            "group_code": GROUP_SYSTEM,
            "remark": "预留：前端各页仍用自己的默认值，等统一抽屉时再收口。",
        },
    ]
    inserted = 0
    for raw in rows:
        key = str(raw["config_key"])
        exists = await session.execute(select(SysConfig.id).where(SysConfig.config_key == key))
        if exists.first() is not None:
            continue
        session.add(SysConfig(**raw))
        inserted += 1
    if inserted:
        await session.commit()
        logger.info("系统参数写入 %s 条", inserted)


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
