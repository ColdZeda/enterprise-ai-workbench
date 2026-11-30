"""v1 路由汇总。新增业务域在这里挂载，不要在 main.py 里逐个 include。"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    assistant,
    auth,
    crm,
    finance,
    inventory,
    kb,
    masterdata,
    meta,
    org,
    purchase,
    sales,
)

api_router = APIRouter()
api_router.include_router(meta.router, prefix="/meta", tags=["meta"])
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(org.router, prefix="/org", tags=["org"])
api_router.include_router(masterdata.router, prefix="/md", tags=["masterdata"])
api_router.include_router(purchase.router, prefix="/purchase", tags=["purchase"])
api_router.include_router(inventory.router, prefix="/inv", tags=["inventory"])
api_router.include_router(finance.router, prefix="/fin", tags=["finance"])
api_router.include_router(assistant.router, prefix="/assistant", tags=["assistant"])
api_router.include_router(kb.router, prefix="/kb", tags=["kb"])
api_router.include_router(crm.router, prefix="/crm", tags=["crm"])
api_router.include_router(sales.router, prefix="/so", tags=["sales"])
