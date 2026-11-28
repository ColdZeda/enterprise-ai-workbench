"""运行信息：给前端和运维确认"连的是哪个环境、业务日是几号"。"""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter

from app import __version__
from app.core.config import get_settings
from app.core.responses import ApiEnvelope, ok

router = APIRouter()


@router.get("", response_model=ApiEnvelope, summary="运行信息")
async def read_meta() -> ApiEnvelope:
    settings = get_settings()
    now_utc = datetime.now(UTC)
    business_now = now_utc.astimezone(ZoneInfo(settings.business_timezone))
    return ok(
        {
            "name": settings.app_name,
            "version": __version__,
            "env": settings.app_env,
            "utc_now": now_utc.isoformat(),
            "business_timezone": settings.business_timezone,
            "business_date": business_now.date().isoformat(),
        }
    )
