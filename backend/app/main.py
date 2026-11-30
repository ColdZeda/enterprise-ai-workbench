"""应用入口。

`create_app()` 可注入 `Settings`，便于测试；模块级 `app` 供 uvicorn 直接使用：

    uv run uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import __version__
from app.api.health import router as health_router
from app.api.v1 import api_router
from app.core.config import Settings, get_settings
from app.core.csrf import CSRFMiddleware
from app.core.db import dispose_engine
from app.core.errors import register_exception_handlers
from app.core.logging import get_logger, setup_logging
from app.core.middleware import TraceIdMiddleware
from app.jobs import agent_scheduler, crm_recycle

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    logger.info(
        "%s v%s 已启动 env=%s db=%s",
        settings.app_name,
        __version__,
        settings.app_env,
        settings.database_url.rsplit("@", 1)[-1],
    )
    crm_recycle.start()
    agent_scheduler.start()
    yield
    await agent_scheduler.stop()
    await crm_recycle.stop()
    await dispose_engine()
    logger.info("已关闭，连接池已释放")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        # 只由配置决定，且 prod 强制关：调试模式会把堆栈返给客户端
        debug=settings.debug and not settings.is_prod,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        lifespan=lifespan,
    )
    app.state.settings = settings

    # 注意顺序：后 add 的在**外层**。trace_id 要包住 CSRF 的拒绝响应，
    # 所以 CSRF 先加、trace 后加。
    app.add_middleware(CSRFMiddleware)
    app.add_middleware(TraceIdMiddleware)
    register_exception_handlers(app)

    app.include_router(health_router)
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
