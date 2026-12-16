"""认证与 CSRF：登录态、Cookie 属性、会话撤销、限流、跨站拒绝。

这些用例对应 plan §6.3 的每一条，不是"顺手补的覆盖"。
"""

from __future__ import annotations

import pytest
from app.core.db import session_scope
from app.models.base import STATUS_DISABLED
from app.models.org import User
from app.seed import DEMO_PASSWORD
from httpx import AsyncClient
from sqlalchemy import update
from tests.conftest import auth_headers, login

pytestmark = pytest.mark.db


async def test_login_sets_httponly_access_cookie(client: AsyncClient, seeded: None) -> None:
    resp = await client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": DEMO_PASSWORD}
    )
    assert resp.status_code == 200
    set_cookie = " ; ".join(resp.headers.get_list("set-cookie"))
    assert "eaw_access=" in set_cookie
    assert "HttpOnly" in set_cookie
    # 响应体里绝不能出现令牌
    body = resp.text
    assert "eaw_access=" not in body
    assert "eyJ" not in body


async def test_csrf_cookie_is_readable_by_js(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    csrf_cookie_header = next(
        (c for c in client.cookies.jar if c.name == "eaw_csrf"),
        None,
    )
    assert csrf_cookie_header is not None


async def test_login_response_contains_csrf_token(client: AsyncClient, seeded: None) -> None:
    payload = await login(client, "admin")
    assert payload["csrf_token"]
    assert "workbench:todo" in payload["menu_codes"]  # type: ignore[operator]


async def test_me_requires_login(client: AsyncClient, seeded: None) -> None:
    resp = await client.get("/api/v1/auth/me")
    assert resp.status_code == 401
    assert resp.json()["code"] == "UNAUTHORIZED"


async def test_me_after_login(client: AsyncClient, seeded: None) -> None:
    await login(client, "buyer01")
    resp = await client.get("/api/v1/auth/me")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["user"]["username"] == "buyer01"
    assert data["user"]["phone"] == "13800000002"
    assert data["user"]["email"] == "buyer01@example.com"
    assert data["user"]["role_names"] == ["采购"]
    assert data["data_scope"] == 2  # 采购角色 = 本部门
    assert "purchase:request" in data["menu_codes"]


async def test_wrong_password_is_indistinguishable_from_unknown_user(
    client: AsyncClient, seeded: None
) -> None:
    bad_password = await client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "wrong-password"}
    )
    unknown_user = await client.post(
        "/api/v1/auth/login", json={"username": "no-such-user", "password": "whatever1"}
    )
    assert bad_password.status_code == unknown_user.status_code == 401
    assert bad_password.json()["message"] == unknown_user.json()["message"]


async def test_login_is_throttled_after_repeated_failures(
    client: AsyncClient, seeded: None
) -> None:
    for _ in range(5):
        resp = await client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": "definitely-wrong"}
        )
        assert resp.status_code == 401
    blocked = await client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "definitely-wrong"}
    )
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "RATE_LIMITED"


async def test_logout_revokes_previously_issued_token(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    old_access = client.cookies.get("eaw_access")
    assert old_access

    logout = await client.post("/api/v1/auth/logout", headers=auth_headers(client))
    assert logout.status_code == 200

    # 把旧令牌塞回去，模拟"令牌已被攻击者拿到"。
    # 用显式 Cookie 头而不是 cookie jar：不受 jar 的删除/域匹配行为影响，测的就是令牌本身。
    resp = await client.get("/api/v1/auth/me", headers={"Cookie": f"eaw_access={old_access}"})
    assert resp.status_code == 401
    assert resp.json()["code"] == "TOKEN_INVALID"


async def test_disabled_user_token_stops_working(client: AsyncClient, seeded: None) -> None:
    await login(client, "buyer01")
    async with session_scope() as session:
        await session.execute(
            update(User)
            .where(User.username == "buyer01")
            .values(status=STATUS_DISABLED, token_version=User.token_version + 1)
        )
    resp = await client.get("/api/v1/auth/me")
    assert resp.status_code == 401


async def test_write_without_csrf_header_is_rejected(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.post(
        "/api/v1/org/depts",
        json={"name": "测试部", "code": "TEST"},
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == "CSRF_REJECTED"


async def test_write_with_wrong_csrf_header_is_rejected(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.post(
        "/api/v1/org/depts",
        json={"name": "测试部", "code": "TEST"},
        headers={"X-CSRF-Token": "not-the-right-token"},
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == "CSRF_REJECTED"


async def test_cross_site_origin_is_rejected(client: AsyncClient, seeded: None) -> None:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": DEMO_PASSWORD},
        headers={"Origin": "http://evil.example"},
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == "CSRF_REJECTED"


async def test_same_origin_login_is_allowed(client: AsyncClient, seeded: None) -> None:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": DEMO_PASSWORD},
        headers={"Origin": "http://testserver"},
    )
    assert resp.status_code == 200


async def test_change_password_requires_relogin(client: AsyncClient, seeded: None) -> None:
    await login(client, "buyer01")
    resp = await client.post(
        "/api/v1/auth/change-password",
        json={"old_password": DEMO_PASSWORD, "new_password": "Brand-New-Pass-1"},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["relogin_required"] is True

    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 401

    # 新口令能登录，旧口令不能
    assert (
        await client.post(
            "/api/v1/auth/login", json={"username": "buyer01", "password": DEMO_PASSWORD}
        )
    ).status_code == 401
    assert (
        await client.post(
            "/api/v1/auth/login",
            json={"username": "buyer01", "password": "Brand-New-Pass-1"},
        )
    ).status_code == 200
