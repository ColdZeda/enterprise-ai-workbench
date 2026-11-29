"""v1 路由汇总。新增业务域在这里挂载，不要在 main.py 里逐个 include。"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import auth, meta, org

api_router = APIRouter()
api_router.include_router(meta.router, prefix="/meta", tags=["meta"])
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(org.router, prefix="/org", tags=["org"])
