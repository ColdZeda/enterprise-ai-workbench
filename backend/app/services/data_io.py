"""批量导入导出：客户 / 物料两个模板的解析、校验与出文件。

口径（`plan.md` §1.3 点名它"不是普通 CRUD"，这里是那六件事的落点）：

1. **一份列定义三处用**：下载模板、导入解析、导出表头全取 `COLUMNS`。
   于是"导出 → 改几行 → 再导入"是同一条路，不存在两套格式互相不认识。
2. **整批全有或全无**：任何一行不合法就一行都不写，把错误行全数回给用户。
   半截数据比一次失败更难收拾——用户不知道哪几条进去了。
3. **编码**先 `utf-8-sig` 再 `gb18030`：中文 Windows 上 Excel「另存为 CSV」默认是 GBK。
4. **公式注入**：导出时 `= + - @` 开头的单元格前缀 `'`（Excel 才不会当公式算），
   导入时把那个 `'` 剥掉——不然导出再导入会多出一个引号。
5. **尺寸限制**：文件 ≤ 1 MB、数据行 ≤ 2000，超了直接拒，不边读边截断。
6. **失败策略**与 2 是同一件事：错误清单回前 50 条。

判重：物料按 `code`（库里 + 文件内）；**客户不判重**——客户没有业务主键，同名客户确实可能是两家。
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequestError
from app.core.principal import Principal
from app.models.crm import CrmCustomer
from app.models.purchase import Item
from app.schemas.crm import CustomerIn
from app.schemas.data_io import ImportErrorOut, ImportResultOut
from app.schemas.purchase import ItemIn
from app.services import catalog
from app.services import crm as crm_service

KIND_CUSTOMER: Final = "customer"
KIND_ITEM: Final = "item"

MAX_FILE_BYTES: Final = 1024 * 1024
MAX_ROWS: Final = 2000
MAX_ERRORS: Final = 50
EXPORT_LIMIT: Final = 2000


@dataclass(frozen=True, slots=True)
class Column:
    key: str
    header: str
    required: bool = False


# 模板列顺序 = 导出列顺序。改这里三处一起变，别在别处硬编码列名。
COLUMNS: Final[dict[str, tuple[Column, ...]]] = {
    KIND_CUSTOMER: (
        Column("customer_name", "客户名称", required=True),
        Column("company_name", "公司名称"),
        Column("phone", "电话"),
        Column("tags", "标签"),
        Column("grade", "等级（A/B/C/D）"),
        Column("remark", "备注"),
    ),
    KIND_ITEM: (
        Column("code", "物料编码", required=True),
        Column("name", "物料名称", required=True),
        Column("spec", "规格"),
        Column("unit", "单位"),
        Column("category", "分类"),
        Column("safety_stock", "安全库存"),
        Column("purchase_price", "采购价"),
        Column("remark", "备注"),
    ),
}

# 模板里**故意不给**的列：给了用户会以为写进去就生效。
# 中英文都列一遍——用户手写表头时更可能写「库存数量」，得给他同一句解释。
FROZEN_COLUMNS: Final[dict[str, dict[str, str]]] = {
    KIND_CUSTOMER: {
        "owner_user_id": "客户归属人由导入动作决定（都归到你名下），模板里不放这一列",
        "归属人": "客户归属人由导入动作决定（都归到你名下），模板里不放这一列",
        "is_public": "公海 / 私海由认领与释放操作决定，导入只建私海客户",
    },
    KIND_ITEM: {
        "stock_num": "库存数量只能由收货 / 撤销收货的流水累加，不能导入",
        "库存数量": "库存数量只能由收货 / 撤销收货的流水累加，不能导入",
        "库存": "库存数量只能由收货 / 撤销收货的流水累加，不能导入",
        "id": "主键由系统生成，不要出现在模板里",
    },
}

# 模板第一行的说明（以 # 开头，解析时跳过）
HINTS: Final[dict[str, str]] = {
    KIND_CUSTOMER: "客户导入模板 · 必填：客户名称；等级填 A/B/C/D，留空默认 C；"
    "本行以 # 开头，不会被导入",
    KIND_ITEM: "物料导入模板 · 必填：物料编码、物料名称；编码只能含字母/数字/下划线/连字符；"
    "单位留空默认「件」；库存数量不在此表内；本行以 # 开头，不会被导入",
}

_DANGEROUS_PREFIX: Final = ("=", "+", "-", "@", "\t", "\r")

# pydantic 的英文报错翻成人话；没收录的类型原样回（宁可露英文，也不猜错意思）
_TYPE_HINTS: Final[dict[str, str]] = {
    "missing": "必填",
    "string_too_short": "不能为空",
    "string_too_long": "超出了长度上限",
    "string_pattern_mismatch": "只能包含字母、数字、下划线或连字符",
    "string_type": "应为文本",
    "decimal_parsing": "不是有效数字",
    "decimal_type": "应为数字",
    "int_parsing": "应为整数",
    "int_type": "应为整数",
    "greater_than_equal": "不能小于 0",
    "less_than_equal": "超出了允许范围",
    "literal_error": "取值不在允许范围",
}


def _header_of(kind: str, key: str) -> str:
    for column in COLUMNS[kind]:
        if column.key == key:
            return column.header
    return key


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise BadRequestError("文件编码无法识别，请用 Excel 另存为「CSV UTF-8」再传")


def _escape(value: str) -> str:
    """导出前防公式注入：Excel 会把 `=`/`+`/`-`/`@` 开头的单元格当公式执行。"""
    if value and value[0] in _DANGEROUS_PREFIX:
        return "'" + value
    return value


def _unescape(value: str) -> str:
    """导入时剥掉 `_escape` 加的那个 `'`，否则导出再导入会多一个引号。"""
    if len(value) > 1 and value[0] == "'" and value[1] in _DANGEROUS_PREFIX:
        return value[1:]
    return value


def _friendly(err: object) -> str:
    detail = err if isinstance(err, dict) else {}
    msg = str(detail.get("msg", ""))
    if msg.startswith("Value error, "):
        return msg[len("Value error, ") :]
    hint = _TYPE_HINTS.get(str(detail.get("type", "")))
    if hint:
        return hint
    return msg or "格式不对"


def _model_errors(exc: ValidationError, kind: str, row_no: int) -> list[ImportErrorOut]:
    errors: list[ImportErrorOut] = []
    for raw_err in exc.errors():
        detail = raw_err if isinstance(raw_err, dict) else {}
        loc = detail.get("loc") or ()
        key = str(loc[-1]) if loc else ""
        errors.append(
            ImportErrorOut(row=row_no, column=_header_of(kind, key), message=_friendly(detail))
        )
    return errors


def _required_errors(kind: str, raw: dict[str, str], row_no: int) -> list[ImportErrorOut]:
    return [
        ImportErrorOut(row=row_no, column=column.header, message="必填")
        for column in COLUMNS[kind]
        if column.required and not raw.get(column.key)
    ]


def _map_header(kind: str, header: list[str]) -> list[str | None]:
    """把表头映射成列 key。中文名与英文字段名都认，两种都是我们自己的模板出来的。"""
    by_key = {column.key: column for column in COLUMNS[kind]}
    by_header = {column.header: column for column in COLUMNS[kind]}
    frozen = FROZEN_COLUMNS.get(kind, {})
    mapped: list[str | None] = []
    seen: set[str] = set()
    for cell in header:
        name = cell.strip().lstrip("\ufeff")
        if not name:
            mapped.append(None)
            continue
        if name in frozen:
            raise BadRequestError(f"模板里不能有「{name}」列：{frozen[name]}")
        column = by_key.get(name) or by_header.get(name)
        if column is None:
            raise BadRequestError(f"模板里有不认识的列「{name}」，请用页面上下载的模板")
        if column.key in seen:
            raise BadRequestError(f"列「{name}」在表头里出现了两次")
        seen.add(column.key)
        mapped.append(column.key)
    missing = [column.header for column in COLUMNS[kind] if column.key not in seen]
    if missing:
        raise BadRequestError("模板缺少列：" + "、".join(missing))
    return mapped


def _parse(kind: str, raw: bytes) -> list[tuple[int, dict[str, str]]]:
    if not raw:
        raise BadRequestError("传了个空文件")
    if len(raw) > MAX_FILE_BYTES:
        raise BadRequestError(f"文件超过 {MAX_FILE_BYTES // 1024} KB，请拆成多个文件导入")
    reader = csv.reader(io.StringIO(_decode(raw)))
    key_of: list[str | None] | None = None
    rows: list[tuple[int, dict[str, str]]] = []
    for offset, cells in enumerate(reader, start=1):
        if not any(cell.strip() for cell in cells):
            continue
        # 模板自带的说明行（`#` 开头）与用户自己加的注释都跳过
        if cells[0].lstrip().startswith("#"):
            continue
        if key_of is None:
            key_of = _map_header(kind, cells)
            continue
        if len(rows) >= MAX_ROWS:
            raise BadRequestError(f"单次最多导入 {MAX_ROWS} 行，请拆成多个文件")
        row: dict[str, str] = {}
        for index, cell in enumerate(cells):
            if index < len(key_of) and key_of[index] is not None:
                row[str(key_of[index])] = _unescape(cell.strip())
        rows.append((offset, row))
    if key_of is None:
        raise BadRequestError("文件里没有表头行，请用页面上下载的模板")
    if not rows:
        raise BadRequestError("表头下面没有数据行")
    return rows


def _build_customers(
    principal: Principal, rows: list[tuple[int, dict[str, str]]]
) -> tuple[list[CrmCustomer], list[ImportErrorOut]]:
    errors: list[ImportErrorOut] = []
    customers: list[CrmCustomer] = []
    for row_no, raw in rows:
        row_errors = _required_errors(KIND_CUSTOMER, raw, row_no)
        if row_errors:
            errors.extend(row_errors)
            continue
        payload_data = {key: value for key, value in raw.items() if value}
        try:
            payload = CustomerIn.model_validate(payload_data)
        except ValidationError as exc:
            errors.extend(_model_errors(exc, KIND_CUSTOMER, row_no))
            continue
        customers.append(
            CrmCustomer(
                customer_name=payload.customer_name.strip(),
                company_name=payload.company_name or None,
                phone=payload.phone or None,
                tags=payload.tags or None,
                grade=payload.grade,
                remark=payload.remark or None,
                owner_user_id=principal.user_id,
                dept_id=principal.dept_id,
                is_public=False,
                contact_time=datetime.now(UTC),
            )
        )
    return customers, errors


async def _build_items(
    session: AsyncSession, rows: list[tuple[int, dict[str, str]]]
) -> tuple[list[Item], list[ImportErrorOut]]:
    errors: list[ImportErrorOut] = []
    drafts: list[tuple[int, ItemIn]] = []
    for row_no, raw in rows:
        row_errors = _required_errors(KIND_ITEM, raw, row_no)
        if row_errors:
            errors.extend(row_errors)
            continue
        payload_data = {key: value for key, value in raw.items() if value}
        try:
            payload = ItemIn.model_validate(payload_data)
        except ValidationError as exc:
            errors.extend(_model_errors(exc, KIND_ITEM, row_no))
            continue
        drafts.append((row_no, payload))

    # 文件内重复：同一个编码出现两次，两条都别想进（只报后面那条，前面那条留着）
    seen: set[str] = set()
    unique: list[tuple[int, ItemIn]] = []
    for row_no, payload in drafts:
        if payload.code in seen:
            errors.append(
                ImportErrorOut(
                    row=row_no,
                    column=_header_of(KIND_ITEM, "code"),
                    message=f"编码 {payload.code} 在文件里重复了",
                )
            )
            continue
        seen.add(payload.code)
        unique.append((row_no, payload))

    existing: set[str] = set()
    if unique:
        result = await session.execute(
            select(Item.code).where(Item.code.in_([payload.code for _, payload in unique]))
        )
        existing = {str(code) for code in result.scalars().all()}

    items: list[Item] = []
    for row_no, payload in unique:
        if payload.code in existing:
            errors.append(
                ImportErrorOut(
                    row=row_no,
                    column=_header_of(KIND_ITEM, "code"),
                    message=f"编码 {payload.code} 已在物料档案里存在",
                )
            )
            continue
        items.append(Item(**payload.model_dump()))
    return items, errors


async def import_csv(
    session: AsyncSession, principal: Principal, kind: str, raw: bytes
) -> ImportResultOut:
    """解析 + 校验 + 落库。**有错就一行都不写**，返回逐行错误让用户改完重传。"""
    rows = _parse(kind, raw)
    if kind == KIND_CUSTOMER:
        customers, errors = _build_customers(principal, rows)
        if errors:
            return ImportResultOut(
                kind=kind,
                total=len(rows),
                imported=0,
                error_count=len(errors),
                errors=errors[:MAX_ERRORS],
            )
        session.add_all(customers)
        await session.commit()
        return ImportResultOut(kind=kind, total=len(rows), imported=len(customers), errors=[])

    items, item_errors = await _build_items(session, rows)
    if item_errors:
        return ImportResultOut(
            kind=kind,
            total=len(rows),
            imported=0,
            error_count=len(item_errors),
            errors=item_errors[:MAX_ERRORS],
        )
    session.add_all(items)
    await session.commit()
    return ImportResultOut(kind=kind, total=len(rows), imported=len(items), errors=[])


def build_template(kind: str) -> bytes:
    """模板 = 说明行 + 表头。不带示例数据行，免得用户原样导入灌进一条假数据。"""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow([f"# {HINTS[kind]}"])
    writer.writerow([column.header for column in COLUMNS[kind]])
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


def _cell(obj: object, key: str) -> str:
    value = getattr(obj, key, None)
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


async def export_csv(
    session: AsyncSession,
    principal: Principal,
    kind: str,
    *,
    keyword: str | None = None,
    grade: str | None = None,
    below_safety: bool = False,
) -> tuple[str, bytes]:
    """导出列 = 导入模板列，最多 `EXPORT_LIMIT` 行。筛选条件与页面上的列表一致。"""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow([column.header for column in COLUMNS[kind]])

    if kind == KIND_CUSTOMER:
        customers, _ = await crm_service.list_customers(
            session,
            principal,
            keyword=keyword,
            grade=grade,
            page=1,
            page_size=EXPORT_LIMIT,
        )
        for customer in customers:
            writer.writerow([_escape(_cell(customer, column.key)) for column in COLUMNS[kind]])
    else:
        items, _ = await catalog.list_items(
            session,
            keyword=keyword,
            below_safety=below_safety,
            page=1,
            page_size=EXPORT_LIMIT,
        )
        for item in items:
            writer.writerow([_escape(_cell(item, column.key)) for column in COLUMNS[kind]])

    # 文件名用本地时间：用户下载完看表尾的 `_0930` 不该是 UTC 的钟点
    filename = f"{kind}_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
    return filename, ("\ufeff" + buffer.getvalue()).encode("utf-8")
