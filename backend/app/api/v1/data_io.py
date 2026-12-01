"""批量导入导出接口：模板 / 导入 / 导出，客户与物料各一套。

**不新开菜单码**：客户跟着 `crm:customer`，物料跟着 `md:item`。
页面上的按钮归属哪个页面，就由那个页面的码管；另立一个 `system:import`
只会让"谁能导客户"这句问话多绕一层。

模板与导出回**文件流**（不套 ApiEnvelope），前端 `responseType: 'blob'` 直接存盘；
导入回信封，`data` 里是逐行错误清单（见 `schemas/data_io.py`）。
"""

from __future__ import annotations

from typing import Annotated, Final

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import get_session
from app.core.deps import PrincipalDep
from app.core.errors import NotFoundError
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.services import data_io as service

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]

# 谁有权导 / 导什么：客户跟 CRM，物料跟主数据
KIND_MENU: Final[dict[str, str]] = {
    service.KIND_CUSTOMER: Menu.CRM_CUSTOMER,
    service.KIND_ITEM: Menu.ITEM,
}
KIND_LABEL: Final[dict[str, str]] = {
    service.KIND_CUSTOMER: "客户",
    service.KIND_ITEM: "物料",
}


def _check(kind: str, principal: Principal) -> str:
    menu = KIND_MENU.get(kind)
    if menu is None:
        raise NotFoundError(f"不支持的导入导出类型：{kind}")
    principal.require_menu(menu)
    return kind


def _file_response(filename: str, payload: bytes) -> Response:
    # 文件名保持纯 ASCII：中文名要走 RFC 5987 的 filename*，多一层没必要的兼容
    return Response(
        content=payload,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/templates/{kind}", summary="下载导入模板（CSV）")
async def download_template(kind: str, principal: PrincipalDep) -> Response:
    _check(kind, principal)
    return _file_response(f"{kind}_template.csv", service.build_template(kind))


@router.get("/exports/{kind}", summary="导出为 CSV（沿用列表的筛选条件）")
async def export_csv(
    kind: str,
    principal: PrincipalDep,
    session: SessionDep,
    keyword: Annotated[str | None, Query(max_length=64)] = None,
    grade: Annotated[str | None, Query(max_length=1)] = None,
    below_safety: Annotated[bool, Query()] = False,
) -> Response:
    _check(kind, principal)
    filename, payload = await service.export_csv(
        session, principal, kind, keyword=keyword, grade=grade, below_safety=below_safety
    )
    return _file_response(filename, payload)


@router.post("/imports/{kind}", response_model=ApiEnvelope, summary="导入 CSV（整批全有或全无）")
async def import_csv(
    kind: str,
    request: Request,
    principal: PrincipalDep,
    session: SessionDep,
    file: Annotated[UploadFile, File(description="CSV 文件")],
) -> ApiEnvelope:
    _check(kind, principal)
    raw = await file.read(service.MAX_FILE_BYTES + 1)
    result = await service.import_csv(session, principal, kind, raw)
    label = KIND_LABEL[kind]
    if result.errors:
        detail = f"{label}导入失败：{len(result.errors)} 行有问题，未写入任何数据"
    else:
        detail = f"{label}导入成功 {result.imported} 行"
    audit.set_detail(request, detail, module="io", action=f"import_{kind}")
    return ok(result.model_dump())
