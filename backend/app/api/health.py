"""基础设施探针。

- `/healthz` 存活探针：进程能响应就 200，**不碰数据库**（DB 挂了不该重启 API）。
- `/readyz`  就绪探针：能连库且 pgvector 扩展已装才算就绪。
两者都不套统一信封，保持机器可直接读。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.db import get_sessionmaker
from app.core.logging import get_logger

router = APIRouter(tags=["infra"])
logger = get_logger(__name__)


@router.get("/healthz", summary="存活探针")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


async def _check_database() -> dict[str, Any]:
    result: dict[str, Any] = {"database": False, "pgvector": False}
    try:
        async with get_sessionmaker()() as session:
            await session.execute(text("SELECT 1"))
            result["database"] = True
            row = await session.execute(
                text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
            )
            version = row.scalar_one_or_none()
            if version is not None:
                result["pgvector"] = True
                result["pgvector_version"] = version
    except Exception as exc:
        logger.warning("readyz 数据库检查失败：%s", exc)
        result["error"] = exc.__class__.__name__
    return result


@router.get("/readyz", summary="就绪探针")
async def readyz() -> JSONResponse:
    detail = await _check_database()
    ready = bool(detail["database"] and detail["pgvector"])
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ready" if ready else "not_ready", **detail},
    )
