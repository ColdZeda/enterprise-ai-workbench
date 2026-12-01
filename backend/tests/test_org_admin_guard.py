"""组织管理的准入（期四补丁 E）：读认菜单码，写要超管。

E 只补页面与一道 `is_super`，**不加表、不加码**；这里钉住三件事：

1. 有 `system:dept|role|user` 菜单码、但不是超管，**写得 403、读得 200**；
2. 超管写得进去；
3. `/org/menus` 给角色页渲染勾选框，码与中文名一一对应（前端不硬编码 30 个码）。
"""

from __future__ import annotations

from app.core.db import session_scope
from app.core.menus import ALL_MENU_CODES
from app.models.org import Role, User
from httpx import AsyncClient
from sqlalchemy import select
from tests.conftest import auth_headers, login

ORG_CODES = ("system:dept", "system:role", "system:user")


async def _grant_org_menus(username: str) -> None:
    """给一个非超管账号加上组织管理三个码（模拟"菜单码有、但不是超管"）。"""
    async with session_scope() as session:
        user = (
            await session.execute(select(User).where(User.username == username))
        ).scalar_one()
        role_ids = [int(part) for part in user.role_ids.split(",") if part.strip()]
        roles = (await session.execute(select(Role).where(Role.id.in_(role_ids)))).scalars().all()
        for role in roles:
            codes = [code for code in role.menu_codes.split(",") if code]
            for code in ORG_CODES:
                if code not in codes:
                    codes.append(code)
            role.menu_codes = ",".join(codes)


async def test_menu_codes_alone_cannot_write(client: AsyncClient, seeded: None) -> None:
    await _grant_org_menus("buyer01")
    await login(client, "buyer01")

    # 读：有码就能看
    for path in ("/api/v1/org/depts", "/api/v1/org/roles", "/api/v1/org/users"):
        assert (await client.get(path)).status_code == 200, path

    # 写：全是 403，且说清楚为什么
    writes = [
        ("post", "/api/v1/org/depts", {"name": "越权部", "code": "NOPE"}),
        ("put", "/api/v1/org/depts/1", {"name": "改个名"}),
        ("delete", "/api/v1/org/depts/1", None),
        ("post", "/api/v1/org/roles", {"name": "越权角色", "code": "nope"}),
        ("put", "/api/v1/org/roles/1", {"name": "改个名"}),
        ("delete", "/api/v1/org/roles/1", None),
        ("post", "/api/v1/org/users/1/reset-password", {"new_password": "Eaw@2026demo"}),
        ("delete", "/api/v1/org/users/1", None),
    ]
    for method, path, body in writes:
        resp = await getattr(client, method)(
            path, **({"json": body} if body else {}), headers=auth_headers(client)
        )
        assert resp.status_code == 403, f"{method} {path} -> {resp.status_code}"
        assert "超级管理员" in resp.json()["message"], resp.text


async def test_superuser_can_write(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    created = await client.post(
        "/api/v1/org/depts",
        json={"name": "演示二部", "code": "DEMO2"},
        headers=auth_headers(client),
    )
    assert created.status_code == 200, created.text
    dept_id = created.json()["data"]["id"]

    updated = await client.put(
        f"/api/v1/org/depts/{dept_id}",
        json={"remark": "超管改的"},
        headers=auth_headers(client),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["remark"] == "超管改的"

    removed = await client.delete(f"/api/v1/org/depts/{dept_id}", headers=auth_headers(client))
    assert removed.status_code == 200, removed.text


async def test_menu_codes_have_human_labels(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.get("/api/v1/org/menus")
    assert resp.status_code == 200, resp.text
    items = resp.json()["data"]
    assert len(items) == len(ALL_MENU_CODES)
    by_code = {item["code"]: item["label"] for item in items}
    assert set(by_code) == set(ALL_MENU_CODES)
    # 标签必须是中文人话，不能把码原样又抄一遍（那样页面等于没做）
    assert by_code["system:user"] == "员工管理"
    assert all(label != code for code, label in by_code.items())
