"""v1 路由汇总。新增业务域在这里挂载，不要在 main.py 里逐个 include。"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    agent,
    assistant,
    auth,
    crm,
    data_io,
    finance,
    inventory,
    kb,
    masterdata,
    meta,
    notice,
    org,
    partner,
    prod,
    purchase,
    risk,
    sales,
    settings,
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
api_router.include_router(prod.router, prefix="/prod", tags=["prod"])
api_router.include_router(partner.router, prefix="/partner", tags=["partner"])
api_router.include_router(risk.router, prefix="/risk", tags=["risk"])
api_router.include_router(agent.router, prefix="/agent", tags=["agent"])
api_router.include_router(notice.router, prefix="/notice", tags=["notice"])
api_router.include_router(settings.router, prefix="/settings", tags=["settings"])
api_router.include_router(data_io.router, prefix="/io", tags=["data-io"])
