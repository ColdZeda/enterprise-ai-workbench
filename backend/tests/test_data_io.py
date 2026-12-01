"""批量导入导出（4C-2）。

守的是 `plan.md` §1.3 点名的那六件事：解析 / 编码 / 错误行报告 / 权限 /
公式注入 / 大小限制，外加失败策略（全有或全无）。

行号口径：错误里的行号是**文件里的物理行号**，表头算第 1 行——
测试里自己拼的 CSV 不带说明行，所以第一条数据永远在第 2 行。
"""

from __future__ import annotations

from typing import Any

from app.core.db import session_scope
from app.models.crm import CrmCustomer
from app.models.purchase import Item
from app.models.system import OperLog
from httpx import AsyncClient
from sqlalchemy import func, select
from tests.conftest import csrf_token, login

AUTH = "X-CSRF-Token"

CUSTOMER_HEADER = "客户名称,公司名称,电话,标签,等级（A/B/C/D）,备注"
ITEM_HEADER = "物料编码,物料名称,规格,单位,分类,安全库存,采购价,备注"


def _csv(*lines: str) -> bytes:
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")


async def _import(
    client: AsyncClient, kind: str, payload: bytes, *, filename: str = "data.csv"
) -> tuple[int, dict[str, Any]]:
    resp = await client.post(
        f"/api/v1/io/imports/{kind}",
        files={"file": (filename, payload, "text/csv")},
        headers={AUTH: csrf_token(client)},
    )
    return resp.status_code, resp.json()


async def _count(model: type[Any]) -> int:
    async with session_scope() as session:
        return int((await session.execute(select(func.count()).select_from(model))).scalar_one())


async def test_customer_template_has_bom_and_all_columns(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.get("/api/v1/io/templates/customer")
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/csv")
    assert resp.headers["content-disposition"] == 'attachment; filename="customer_template.csv"'
    # BOM 是 Excel 双击不乱码的前提
    assert resp.content.startswith(b"\xef\xbb\xbf")
    text = resp.content.decode("utf-8-sig")
    header = text.strip().splitlines()[-1]
    assert header == CUSTOMER_HEADER
    # 说明行以 # 开头，导入时会被跳过
    assert text.startswith("# ")


async def test_item_template_excludes_stock_num(client: AsyncClient, seeded: None) -> None:
    """库存数量只能由收货/撤销的流水累加，模板里不能出现这一列。"""
    await login(client, "admin")
    resp = await client.get("/api/v1/io/templates/item")
    text = resp.content.decode("utf-8-sig")
    assert "库存" in text  # 说明行里解释了为什么不给
    assert text.strip().splitlines()[-1] == ITEM_HEADER
    assert "stock_num" not in text


async def test_import_customers_goes_to_me(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    before = await _count(CrmCustomer)
    status, body = await _import(
        client,
        "customer",
        _csv(CUSTOMER_HEADER, "杭州云帆科技,杭州云帆科技有限公司,13800000001,重点,A,展会认识"),
    )
    assert status == 200, body
    result = body["data"]
    assert result["imported"] == 1
    assert result["total"] == 1
    assert result["errors"] == []
    assert await _count(CrmCustomer) == before + 1

    async with session_scope() as session:
        customer = (
            await session.execute(
                select(CrmCustomer).where(CrmCustomer.customer_name == "杭州云帆科技")
            )
        ).scalar_one()
    admin_id = await _user_id("admin")
    assert customer.owner_user_id == admin_id
    assert customer.is_public is False
    assert customer.grade == "A"


async def _user_id(username: str) -> int:
    from app.models.org import User

    async with session_scope() as session:
        return int(
            (await session.execute(select(User.id).where(User.username == username))).scalar_one()
        )


async def test_import_items_creates_rows(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    status, body = await _import(
        client,
        "item",
        _csv(
            ITEM_HEADER,
            "IT-900,新品电机,220V/750W,台,电机,50,880.5,试产备料",
            "IT-901,新品轴承,,,辅料,,,",
        ),
    )
    assert status == 200, body
    assert body["data"]["imported"] == 2
    async with session_scope() as session:
        item = (await session.execute(select(Item).where(Item.code == "IT-900"))).scalar_one()
    assert str(item.safety_stock) == "50.000"
    assert str(item.purchase_price) == "880.5000"
    # 留空的列吃默认值：单位「件」、安全库存 0
    async with session_scope() as session:
        plain = (await session.execute(select(Item).where(Item.code == "IT-901"))).scalar_one()
    assert plain.unit == "件"
    assert str(plain.safety_stock) == "0.000"


async def test_missing_column_is_rejected(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    status, body = await _import(
        client, "customer", _csv("客户名称,公司名称", "只有两列的客户,两列公司")
    )
    assert status == 400, body
    assert "模板缺少列" in body["message"]
    assert "电话" in body["message"]


async def test_unknown_and_frozen_columns_are_rejected(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    status, body = await _import(
        client, "customer", _csv(f"{CUSTOMER_HEADER},微信号", "某客户,,,c,,,wx001")
    )
    assert status == 400
    assert "不认识的列" in body["message"]

    status, body = await _import(
        client, "item", _csv(f"{ITEM_HEADER},stock_num", "IT-902,某物料,,件,,0,0,,5")
    )
    assert status == 400
    assert "不能导入" in body["message"]


async def test_one_bad_row_blocks_the_whole_batch(client: AsyncClient, seeded: None) -> None:
    """整批全有或全无：第二行等级乱写，第一行也不许进。"""
    await login(client, "admin")
    before = await _count(CrmCustomer)
    status, body = await _import(
        client,
        "customer",
        _csv(
            CUSTOMER_HEADER,
            "好客户,,,A 级随意,,",  # 标签列随便是文本，不算错
            "坏客户,,,,甲,",  # 等级不在 A/B/C/D
        ),
    )
    assert status == 200, body
    result = body["data"]
    assert result["imported"] == 0
    assert result["total"] == 2
    assert result["error_count"] == 1
    assert result["errors"][0]["row"] == 3
    assert result["errors"][0]["column"] == "等级（A/B/C/D）"
    assert "等级只能是 A / B / C / D" in result["errors"][0]["message"]
    assert await _count(CrmCustomer) == before


async def test_missing_required_field_reports_column(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    status, body = await _import(client, "customer", _csv(CUSTOMER_HEADER, ",空名公司,,,,"))
    assert status == 200
    error = body["data"]["errors"][0]
    assert (error["row"], error["column"], error["message"]) == (2, "客户名称", "必填")


async def test_duplicate_code_in_file(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    status, body = await _import(
        client, "item", _csv(ITEM_HEADER, "IT-903,甲,,件,,0,0,", "IT-903,乙,,件,,0,0,")
    )
    assert status == 200
    result = body["data"]
    assert result["imported"] == 0
    assert "重复" in result["errors"][0]["message"]
    assert result["errors"][0]["row"] == 3


async def test_duplicate_code_in_database(client: AsyncClient, seeded: None) -> None:
    """种子里的 IT-001 已存在：再导一次必须被拦住，不能悄悄改掉原物料。"""
    await login(client, "admin")
    status, body = await _import(client, "item", _csv(ITEM_HEADER, "IT-001,改名试试,,件,,0,0,"))
    assert status == 200
    assert body["data"]["imported"] == 0
    assert "已在物料档案里存在" in body["data"]["errors"][0]["message"]
    async with session_scope() as session:
        item = (await session.execute(select(Item).where(Item.code == "IT-001"))).scalar_one()
    assert item.name != "改名试试"


async def test_export_follows_filters(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    await _import(
        client,
        "customer",
        _csv(
            CUSTOMER_HEADER,
            "甲客户,甲公司,,,A,",
            "乙客户,乙公司,,,C,",
        ),
    )
    resp = await client.get("/api/v1/io/exports/customer", params={"grade": "A"})
    assert resp.status_code == 200, resp.text
    assert resp.content.startswith(b"\xef\xbb\xbf")
    lines = resp.content.decode("utf-8-sig").strip().splitlines()
    assert lines[0] == CUSTOMER_HEADER
    names = [line.split(",")[0] for line in lines[1:]]
    assert "甲客户" in names
    assert "乙客户" not in names


async def test_export_escapes_formulas_and_import_unescapes(
    client: AsyncClient, seeded: None
) -> None:
    """导出给 `=` 开头的单元格加 `'`（防 Excel 当公式算），导入时剥掉——round-trip 不变形。"""
    await login(client, "admin")
    await _import(client, "customer", _csv(CUSTOMER_HEADER, "=1+1,=HYPERLINK(1),,,,"))

    resp = await client.get("/api/v1/io/exports/customer", params={"keyword": "1+1"})
    lines = resp.content.decode("utf-8-sig").strip().splitlines()
    assert lines[1].startswith("'=1+1")

    # 把导出的文件原样导回去：新客户的名称必须还是 `=1+1`，不是 `'=1+1`
    status, body = await _import(client, "customer", resp.content)
    assert status == 200, body
    assert body["data"]["imported"] == 1
    async with session_scope() as session:
        names = (await session.execute(select(CrmCustomer.customer_name))).scalars().all()
    assert "=1+1" in names
    assert "'=1+1" not in names


async def test_gbk_file_is_accepted(client: AsyncClient, seeded: None) -> None:
    """中文 Windows 的 Excel 默认存 GBK；能读就别逼用户另存。"""
    await login(client, "admin")
    payload = (CUSTOMER_HEADER + "\r\n国标编码客户,国标公司,,,B,\r\n").encode("gb18030")
    status, body = await _import(client, "customer", payload)
    assert status == 200, body
    assert body["data"]["imported"] == 1


async def test_oversized_file_is_rejected(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    payload = _csv(CUSTOMER_HEADER, "大客户" + "x" * (1024 * 1024))
    status, body = await _import(client, "customer", payload)
    assert status == 400
    assert "KB" in body["message"]


async def test_import_follows_domain_menu(client: AsyncClient, seeded: None) -> None:
    """客户跟 `crm:customer`，物料跟 `md:item`：不新开码，也不许跨域借码。"""
    await login(client, "buyer01")  # 采购：有 md:item，没有 crm:customer
    assert (await client.get("/api/v1/io/templates/item")).status_code == 200
    assert (await client.get("/api/v1/io/templates/customer")).status_code == 403

    await login(client, "sales01")  # 销售：反过来
    assert (await client.get("/api/v1/io/templates/customer")).status_code == 200
    assert (await client.get("/api/v1/io/exports/item")).status_code == 403


async def test_import_is_audited(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    await _import(client, "customer", _csv(CUSTOMER_HEADER, "审计客户,,,C,,"))
    async with session_scope() as session:
        log = (
            await session.execute(select(OperLog).where(OperLog.action == "import_customer"))
        ).scalar_one()
    assert log.module == "io"
    assert "导入成功 1 行" in (log.detail or "")
