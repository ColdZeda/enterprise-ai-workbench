"""知识库接口：文档上传 / 列表 / 详情 / 重灌向量 / 问答。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session
from app.core.deps import require_menu
from app.core.errors import BadRequestError, NotFoundError
from app.core.menus import Menu
from app.core.principal import Principal
from app.core.responses import ApiEnvelope, ok
from app.kb.parsing import SUPPORTED_SUFFIXES, ParseError
from app.kb.search import search
from app.models.kb import CATEGORY_LABELS, KbChunk, KbDocument
from app.schemas.common import PageResult
from app.schemas.kb import (
    AnswerOut,
    AskIn,
    ChunkOut,
    DocumentDetailOut,
    DocumentOut,
    HitOut,
    UploadResultOut,
    VersionOut,
)
from app.services.kb import embed_document, ingest_document, restore_version

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]
DocAccess = Annotated[Principal, Depends(require_menu(Menu.KB_DOC))]
AskAccess = Annotated[Principal, Depends(require_menu(Menu.KB_ASK))]

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def _scope_filter(statement: Select[Any], principal: Principal) -> Select[Any]:
    """文档可见范围：全员 / 本部门。`role` 档暂不生效（Principal 没有角色集合）。"""
    if principal.sees_all:
        return statement
    allowed = KbDocument.perm_scope == "all"
    if principal.dept_id is not None:
        allowed = allowed | (
            (KbDocument.perm_scope == "dept")
            & KbDocument.perm_targets.contains([principal.dept_id])
        )
    return statement.where(allowed)


@router.post("/documents", response_model=ApiEnvelope, summary="上传知识库文档")
async def upload_document(
    principal: DocAccess,
    session: SessionDep,
    file: Annotated[UploadFile, File(description="md / txt / docx / pdf")],
    title: Annotated[str, Form()] = "",
    category: Annotated[str, Form()] = "other",
    perm_scope: Annotated[str, Form()] = "all",
) -> ApiEnvelope:
    if category not in CATEGORY_LABELS:
        raise BadRequestError(f"未知分类 {category}")
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise BadRequestError("文件超过 10 MB")

    source_name = file.filename or "upload.md"
    suffix = source_name[source_name.rfind(".") :].lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise BadRequestError(f"不支持的文件类型，仅支持 {'、'.join(SUPPORTED_SUFFIXES)}")

    try:
        document, created = await ingest_document(
            session,
            principal,
            title=title.strip(),
            category=category,
            source_name=source_name,
            data=data,
            perm_scope=perm_scope,
        )
    except ParseError as exc:
        raise BadRequestError(str(exc)) from exc

    return ok(
        UploadResultOut(
            document=DocumentOut.model_validate(document), created_new_version=created
        ).model_dump()
    )


@router.get("/documents/{document_id}/versions", response_model=ApiEnvelope, summary="历史版本")
async def list_versions(
    document_id: int, principal: DocAccess, session: SessionDep
) -> ApiEnvelope:
    document = await session.get(KbDocument, document_id)
    if document is None:
        raise NotFoundError("文档不存在")
    rows = (
        (
            await session.execute(
                select(KbDocument)
                .where(KbDocument.title == document.title)
                .order_by(KbDocument.version.desc())
            )
        )
        .scalars()
        .all()
    )
    return ok([VersionOut.model_validate(row).model_dump() for row in rows])


@router.post("/documents/{document_id}/restore", response_model=ApiEnvelope, summary="回滚到该版本")
async def restore_document_version(
    document_id: int, principal: DocAccess, session: SessionDep
) -> ApiEnvelope:
    document = await restore_version(session, document_id)
    if document is None:
        raise NotFoundError("文档不存在")
    await session.commit()
    return ok(DocumentOut.model_validate(document).model_dump())


@router.get("/documents", response_model=ApiEnvelope, summary="文档列表")
async def list_documents(
    principal: DocAccess,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiEnvelope:
    base = _scope_filter(select(KbDocument).where(KbDocument.is_current.is_(True)), principal)
    total = (
        await session.execute(select(func.count()).select_from(base.subquery()))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                base.order_by(KbDocument.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return ok(
        PageResult[DocumentOut](
            items=[DocumentOut.model_validate(row) for row in rows],
            total=total,
            page=page,
            page_size=page_size,
        ).model_dump()
    )


@router.get("/documents/{document_id}", response_model=ApiEnvelope, summary="文档详情与切片")
async def document_detail(
    document_id: int, principal: DocAccess, session: SessionDep
) -> ApiEnvelope:
    document = (
        await session.execute(
            _scope_filter(select(KbDocument).where(KbDocument.id == document_id), principal)
        )
    ).scalar_one_or_none()
    if document is None:
        raise NotFoundError("文档不存在")

    chunks = (
        (
            await session.execute(
                select(KbChunk)
                .where(KbChunk.doc_id == document_id)
                .order_by(KbChunk.ordinal)
                .limit(200)
            )
        )
        .scalars()
        .all()
    )
    detail = DocumentDetailOut.model_validate(document)
    detail.chunks = [ChunkOut.model_validate(chunk) for chunk in chunks]
    return ok(detail.model_dump())


@router.post("/documents/{document_id}/reindex", response_model=ApiEnvelope, summary="重灌向量")
async def reindex_document(
    document_id: int, principal: DocAccess, session: SessionDep
) -> ApiEnvelope:
    document = await session.get(KbDocument, document_id)
    if document is None:
        raise NotFoundError("文档不存在")
    ok_flag = await embed_document(document_id)
    await session.refresh(document)
    return ok({"reindexed": ok_flag, "document": DocumentOut.model_validate(document).model_dump()})


@router.post("/ask", response_model=ApiEnvelope, summary="知识库问答")
async def ask(principal: AskAccess, session: SessionDep, payload: AskIn) -> ApiEnvelope:
    result = await search(session, principal, payload.question)
    conf = get_settings()
    return ok(
        AnswerOut(
            question=result.question,
            answer=result.answer,
            rejected=result.rejected,
            reason=result.reason,
            degraded=list(result.degraded),
            hits=[HitOut.model_validate(hit) for hit in result.hits],
            threshold=conf.kb_answer_min_score,
        ).model_dump()
    )
