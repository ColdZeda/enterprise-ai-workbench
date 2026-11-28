"""v1 路由汇总。新增业务域在这里挂载，不要在 main.py 里逐个 include。"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import meta

api_router = APIRouter()
api_router.include_router(meta.router, prefix="/meta", tags=["meta"])
