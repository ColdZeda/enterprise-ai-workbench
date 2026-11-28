"""探针与统一响应外壳。"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from app.core.config import get_settings
from httpx import AsyncClient


async def test_healthz_ok(client: AsyncClient) -> None:
    resp = await client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_trace_id_header_present(client: AsyncClient) -> None:
    resp = await client.get("/healthz")
    trace_id = resp.headers["X-Trace-Id"]
    assert len(trace_id) >= 8


async def test_trace_id_is_reused_when_client_supplies_one(client: AsyncClient) -> None:
    resp = await client.get("/healthz", headers={"X-Trace-Id": "abc12345678"})
    assert resp.headers["X-Trace-Id"] == "abc12345678"


async def test_trace_id_rejects_garbage(client: AsyncClient) -> None:
    resp = await client.get("/healthz", headers={"X-Trace-Id": "x"})
    assert resp.headers["X-Trace-Id"] != "x"


async def test_trace_id_reaches_envelope(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/meta", headers={"X-Trace-Id": "trace-in-body-1"})
    body = resp.json()
    assert body["trace_id"] == "trace-in-body-1"
    assert body["trace_id"] == resp.headers["X-Trace-Id"]


async def test_meta_envelope_shape(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/meta")
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == "OK"
    assert set(body) == {"code", "message", "data", "trace_id"}
    data = body["data"]
    assert data["env"] == get_settings().app_env
    expected_date = datetime.now(ZoneInfo(get_settings().business_timezone)).date().isoformat()
    assert data["business_date"] == expected_date


async def test_unknown_route_returns_envelope_404(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/definitely-not-here")
    assert resp.status_code == 404
    body = resp.json()
    assert body["code"] == "NOT_FOUND"
    assert body["trace_id"] == resp.headers["X-Trace-Id"]


@pytest.mark.db
async def test_readyz_reports_database_and_pgvector(client: AsyncClient) -> None:
    resp = await client.get("/readyz")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "ready"
    assert body["database"] is True
    assert body["pgvector"] is True
