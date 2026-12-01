"""权限负向测试：越权必须被拒，而且**详情与写操作也要拒**。

plan §7 期一门槛里点名的那条——
"越权：低权限用户读/写他人数据被拒（有测试，不只测列表）"——就是这个文件。
只测列表页是常见假阳性：列表过滤了，但详情接口照样能按 ID 拿到别人的数据。
"""

from __future__ import annotations

import pytest
from app.core.menus import Menu
from httpx import AsyncClient
from tests.conftest import auth_headers, login

pytestmark = pytest.mark.db


async def _create_role(
    client: AsyncClient,
    *,
    code: str,
    name: str,
    menu_codes: list[str],
    data_scope: int,
) -> dict[str, object]:
    resp = await client.post(
        "/api/v1/org/roles",
        json={"code": code, "name": name, "menu_codes": menu_codes, "data_scope": data_scope},
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text
    data: dict[str, object] = resp.json()["data"]
    return data


async def _create_user(
    client: AsyncClient,
    *,
    username: str,
    dept_id: int,
    role_ids: list[int],
    real_name: str = "测试员",
) -> dict[str, object]:
    resp = await client.post(
        "/api/v1/org/users",
        json={
            "username": username,
            "password": "Eaw@2026demo",
            "real_name": real_name,
            "dept_id": dept_id,
            "role_ids": role_ids,
        },
        headers=auth_headers(client),
    )
    assert resp.status_code == 200, resp.text
    data: dict[str, object] = resp.json()["data"]
    return data


async def test_super_admin_sees_all_users(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.get("/api/v1/org/users")
    assert resp.status_code == 200
    assert resp.json()["data"]["total"] == 4


async def test_dept_scope_only_lists_own_department(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    # 采购角色原本没有 system:user 菜单，这里补上，专门测"有页面权限 + 本部门范围"
    await client.put(
        "/api/v1/org/roles/2",
        json={"menu_codes": [Menu.TODO, Menu.ITEM, Menu.SUPPLIER, Menu.USER]},
        headers=auth_headers(client),
    )

    await login(client, "buyer01")  # 采购部（dept 2），data_scope=2
    resp = await client.get("/api/v1/org/users")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["total"] == 1
    assert data["items"][0]["username"] == "buyer01"


async def test_dept_scoped_user_cannot_read_other_dept_user(
    client: AsyncClient, seeded: None
) -> None:
    await login(client, "admin")
    all_users = (await client.get("/api/v1/org/users")).json()["data"]["items"]
    admin_id = next(u["id"] for u in all_users if u["username"] == "admin")

    # 换成采购身份：给采购角色补上 system:user 菜单，模拟"有页面权限但不是超管"
    await client.put(
        "/api/v1/org/roles/2",
        json={"menu_codes": [Menu.TODO, Menu.ITEM, Menu.SUPPLIER, Menu.USER]},
        headers=auth_headers(client),
    )
    await login(client, "buyer01")
    resp = await client.get(f"/api/v1/org/users/{admin_id}")
    assert resp.status_code == 404, "跨部门读详情必须拒绝，且不暴露该 ID 是否存在"


async def test_missing_menu_code_is_forbidden(client: AsyncClient, seeded: None) -> None:
    await login(client, "buyer01")  # 采购角色没有 system:role
    resp = await client.get("/api/v1/org/roles")
    assert resp.status_code == 403
    assert resp.json()["code"] == "FORBIDDEN"


async def test_non_super_cannot_create_role(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    await client.put(
        "/api/v1/org/roles/2",
        json={"menu_codes": [Menu.TODO, Menu.ROLE]},
        headers=auth_headers(client),
    )
    await login(client, "buyer01")
    resp = await client.post(
        "/api/v1/org/roles",
        json={"code": "sneaky", "name": "偷偷建的角色", "menu_codes": [Menu.TODO]},
        headers=auth_headers(client),
    )
    assert resp.status_code == 403


async def test_cannot_grant_permissions_you_do_not_have(
    client: AsyncClient, second_client: AsyncClient, seeded: None
) -> None:
    await login(client, "admin")
    admin_role_id = 1
    manager_role = await _create_role(
        client,
        code="dept_manager",
        name="部门主管",
        menu_codes=[Menu.TODO, Menu.USER, Menu.DEPT],
        data_scope=2,
    )
    await _create_user(
        client,
        username="mgr01",
        dept_id=2,
        role_ids=[int(manager_role["id"])],  # type: ignore[arg-type]
        real_name="部门主管",
    )

    await login(second_client, "mgr01")
    escalate = await second_client.post(
        "/api/v1/org/users",
        json={
            "username": "hacker01",
            "password": "Eaw@2026demo",
            "real_name": "提权测试",
            "dept_id": 2,
            "role_ids": [admin_role_id],
        },
        headers=auth_headers(second_client),
    )
    assert escalate.status_code == 403, "不能把 admin 角色分配出去——那是提权"
    # 期四补丁 E 起，组织写操作在接口层就先挡一道（"仅超级管理员"）；
    # 服务里"不具备的菜单码不能授出"仍然保留，是第二道闸——两条都是 403，别把措辞写死。
    assert escalate.json()["message"], "403 必须带一句人话"


async def test_cannot_delete_self(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.delete("/api/v1/org/users/1", headers=auth_headers(client))
    assert resp.status_code == 403


async def test_cannot_disable_self(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.put("/api/v1/org/users/1", json={"status": 0}, headers=auth_headers(client))
    assert resp.status_code == 403


async def test_dept_with_users_cannot_be_deleted(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.delete("/api/v1/org/depts/2", headers=auth_headers(client))
    assert resp.status_code == 409


async def test_builtin_role_cannot_be_deleted(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.delete("/api/v1/org/roles/1", headers=auth_headers(client))
    assert resp.status_code == 409


async def test_duplicate_username_is_conflict(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.post(
        "/api/v1/org/users",
        json={
            "username": "buyer01",
            "password": "Eaw@2026demo",
            "real_name": "重复用户名",
            "dept_id": 2,
            "role_ids": [2],
        },
        headers=auth_headers(client),
    )
    assert resp.status_code == 409


async def test_unknown_menu_code_is_rejected(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    resp = await client.post(
        "/api/v1/org/roles",
        json={"code": "bad_role", "name": "坏角色", "menu_codes": ["not:a:menu"]},
        headers=auth_headers(client),
    )
    assert resp.status_code == 400
    assert "未知菜单码" in resp.json()["message"]
