"""智能体任务测试：模板执行、日志、站内消息、定时到点判断、权限。

**模型只写文案，判定全在规则**——所以这些用例在无 key 的情况下也必须全绿：
`provider` 会是 `rule`，`fallback_reason` 是 `no_endpoint`，消息照发。
"""

from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

import pytest
from app.core.db import session_scope
from app.core.errors import NotFoundError
from app.core.ids import join_list
from app.core.principal import Principal
from app.core.security import hash_password
from app.models.agent import (
    LOG_SUCCESS,
    TPL_FOLLOW_REMIND,
    TPL_RISK_SCAN,
    AgentExecLog,
    AgentTask,
)
from app.models.base import DATA_SCOPE_ALL
from app.models.notice import Notice
from app.models.org import Role, User
from app.models.risk import BizRisk
from app.seed import DEMO_PASSWORD
from app.services import agent as service
from app.services import notice as notice_service
from httpx import AsyncClient
from sqlalchemy import func, select
from tests.conftest import auth_headers, login

pytestmark = pytest.mark.db


async def _admin() -> Principal:
    async with session_scope() as session:
        user = (await session.execute(select(User).where(User.username == "admin"))).scalar_one()
        return Principal(
            user_id=user.id,
            username=user.username,
            real_name=user.real_name,
            dept_id=user.dept_id,
            is_super=True,
            data_scope=DATA_SCOPE_ALL,
        )


async def _make_user(username: str, *, menu_codes: list[str]) -> int:
    async with session_scope() as session:
        role = Role(
            name=f"测试角色-{username}",
            code=f"test_{username}",
            menu_codes=join_list(menu_codes),
            data_scope=DATA_SCOPE_ALL,
            is_builtin=False,
        )
        session.add(role)
        await session.flush()
        user = User(
            username=username,
            password_hash=hash_password(DEMO_PASSWORD),
            real_name=f"测试-{username}",
            dept_id=None,
            role_ids=join_list([role.id]),
        )
        session.add(user)
        await session.commit()
        return user.id


async def _task_by_template(template_key: str) -> AgentTask:
    async with session_scope() as session:
        task = (
            await session.execute(select(AgentTask).where(AgentTask.template_key == template_key))
        ).scalar_one()
        return task


async def _admin_notices(user_id: int) -> list[Notice]:
    async with session_scope() as session:
        return list(
            (
                await session.execute(
                    select(Notice).where(Notice.receive_user_id == user_id).order_by(Notice.id)
                )
            )
            .scalars()
            .all()
        )


# ---- 模板与执行 ----


async def test_run_risk_scan_writes_risks_and_notice(seeded: None) -> None:
    admin = await _admin()
    task = await _task_by_template(TPL_RISK_SCAN)

    async with session_scope() as session:
        log = await service.run_task(session, task, trigger_source="manual")
        assert log.status == LOG_SUCCESS
        assert log.provider == "rule", "没配模型端点时必须降级为规则"
        assert log.fallback_reason == "no_endpoint"
        assert log.output is not None and "风险巡检完成" in log.output
        assert "AI 摘要" not in log.output, "降级时不能编一段假的 AI 摘要"

    async with session_scope() as session:
        risks = (await session.execute(select(func.count()).select_from(BizRisk))).scalar_one()
    assert risks == 3, "规则部分必须真的扫出三条风险"

    notices = await _admin_notices(admin.user_id)
    assert len(notices) == 1
    assert notices[0].title == task.agent_name
    assert notices[0].is_read == 0


async def test_follow_reminder_sends_personal_message(seeded: None) -> None:
    task = await _task_by_template(TPL_FOLLOW_REMIND)
    async with session_scope() as session:
        log = await service.run_task(session, task, trigger_source="manual")
        assert log.status == LOG_SUCCESS

    # 李娜归 sales01，提醒该发给他
    async with session_scope() as session:
        sales_id = (
            await session.execute(select(User.id).where(User.username == "sales01"))
        ).scalar_one()
    notices = await _admin_notices(sales_id)
    assert len(notices) == 1
    assert "跟进" in notices[0].title
    assert "李娜" in notices[0].content or "海翔" in notices[0].content


async def test_run_updates_last_run_at_and_log(seeded: None) -> None:
    task = await _task_by_template(TPL_RISK_SCAN)
    assert task.last_run_at is None
    async with session_scope() as session:
        await service.run_task(session, task, trigger_source="manual")

    async with session_scope() as session:
        refreshed = await session.get(AgentTask, task.id)
        assert refreshed is not None
        assert refreshed.last_run_at is not None
        logs = list((await session.execute(select(AgentExecLog))).scalars().all())
    assert len(logs) == 1
    assert logs[0].status == LOG_SUCCESS
    assert logs[0].finished_at is not None


async def test_unknown_template_is_rejected(seeded: None) -> None:
    admin = await _admin()
    async with session_scope() as session:
        task = AgentTask(
            agent_name="野生任务",
            template_key="nope",
            trigger_type="manual",
            biz_prompt="x",
            enable=1,
            created_by=admin.user_id,
        )
        session.add(task)
        await session.commit()
        with pytest.raises(NotFoundError, match="未知的智能体模板"):
            await service.run_task(session, task, trigger_source="manual")


# ---- 定时到点判断 ----


async def test_due_tasks_matches_minute_and_skips_today(seeded: None) -> None:
    admin = await _admin()
    # ⚠️ 别写死日期：`run_task` 用的真实时钟会写 `last_run_at`，而"当天不再触发"比的是
    # **日期**。写死 2026-12-01 的话，跨过午夜这个用例就会红（2026-12-02 00:45 撞上过）。
    moment = datetime.now(ZoneInfo("Asia/Shanghai")).replace(
        hour=8, minute=0, second=0, microsecond=0
    )
    async with session_scope() as session:
        task = AgentTask(
            agent_name="准点任务",
            template_key=TPL_RISK_SCAN,
            trigger_type="daily",
            daily_at=time(8, 0),
            biz_prompt="x",
            enable=1,
            created_by=admin.user_id,
        )
        session.add(task)
        await session.commit()
        task_id = task.id

    async with session_scope() as session:
        due = await service.due_tasks(session, moment)
        assert any(item.id == task_id for item in due)

    # 跑过之后当天不应再触发
    async with session_scope() as session:
        task = await session.get(AgentTask, task_id)
        assert task is not None
        await service.run_task(session, task, trigger_source="daily")

    async with session_scope() as session:
        due = await service.due_tasks(session, moment)
        assert all(item.id != task_id for item in due)


async def test_disabled_task_is_not_due(seeded: None) -> None:
    moment = datetime(2026, 12, 1, 8, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    async with session_scope() as session:
        task = (
            await session.execute(select(AgentTask).where(AgentTask.template_key == TPL_RISK_SCAN))
        ).scalar_one()
        task.enable = 0
        await session.commit()

    async with session_scope() as session:
        due = await service.due_tasks(session, moment)
    assert due == []


# ---- 站内消息 ----


async def test_notice_read_flow(seeded: None) -> None:
    admin = await _admin()
    async with session_scope() as session:
        for index in range(3):
            await notice_service.send(
                session,
                receive_user_id=admin.user_id,
                title=f"消息 {index}",
                content="正文",
            )
        await session.commit()

    async with session_scope() as session:
        assert await notice_service.unread_count(session, admin.user_id) == 3
        rows, total = await notice_service.list_notices(session, admin.user_id)
        assert total == 3
        target = rows[0].id

    async with session_scope() as session:
        assert await notice_service.mark_read(session, admin.user_id, target) is True
        await session.commit()
    async with session_scope() as session:
        assert await notice_service.unread_count(session, admin.user_id) == 2

    async with session_scope() as session:
        changed = await notice_service.mark_all_read(session, admin.user_id)
        await session.commit()
    assert changed == 2
    async with session_scope() as session:
        assert await notice_service.unread_count(session, admin.user_id) == 0


async def test_cannot_read_other_users_notice(seeded: None) -> None:
    admin = await _admin()
    async with session_scope() as session:
        sales_id = (
            await session.execute(select(User.id).where(User.username == "sales01"))
        ).scalar_one()
        notice = await notice_service.send(
            session, receive_user_id=sales_id, title="给销售的", content="正文"
        )
        assert notice is not None
        notice_id = notice.id
        await session.commit()

    async with session_scope() as session:
        assert await notice_service.mark_read(session, admin.user_id, notice_id) is False
        await session.commit()


# ---- 接口层 ----


async def test_api_templates_and_run(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    templates = await client.get("/api/v1/agent/templates", headers=auth_headers(client))
    assert templates.status_code == 200, templates.text
    assert len(templates.json()["data"]) == 4

    tasks = await client.get("/api/v1/agent/tasks", headers=auth_headers(client))
    assert tasks.status_code == 200, tasks.text
    task_id = tasks.json()["data"]["items"][0]["id"]

    ran = await client.post(f"/api/v1/agent/tasks/{task_id}/run", headers=auth_headers(client))
    assert ran.status_code == 200, ran.text
    assert ran.json()["data"]["status"] == LOG_SUCCESS
    assert ran.json()["data"]["provider"] == "rule"

    logs = await client.get(
        "/api/v1/agent/logs", params={"task_id": task_id}, headers=auth_headers(client)
    )
    assert logs.status_code == 200, logs.text
    assert logs.json()["data"]["total"] == 1


async def test_api_create_task_validates_template(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    response = await client.post(
        "/api/v1/agent/tasks",
        json={
            "agent_name": "假模板",
            "template_key": "not_a_template",
            "trigger_type": "manual",
            "biz_prompt": "x",
        },
        headers=auth_headers(client),
    )
    assert response.status_code == 400, response.text


async def test_api_create_daily_task_requires_time(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    response = await client.post(
        "/api/v1/agent/tasks",
        json={
            "agent_name": "没写时刻",
            "template_key": TPL_RISK_SCAN,
            "trigger_type": "daily",
            "biz_prompt": "x",
        },
        headers=auth_headers(client),
    )
    assert response.status_code == 400, response.text


async def test_api_notice_bell(client: AsyncClient, seeded: None) -> None:
    await login(client, "admin")
    admin_id = (await client.get("/api/v1/auth/me", headers=auth_headers(client))).json()["data"][
        "user"
    ]["id"]

    async with session_scope() as session:
        await notice_service.send(
            session, receive_user_id=admin_id, title="铃铛测试", content="正文"
        )
        await session.commit()

    count = await client.get("/api/v1/notice/unread-count", headers=auth_headers(client))
    assert count.status_code == 200, count.text
    assert count.json()["data"]["unread"] == 1

    listed = await client.get("/api/v1/notice/list", headers=auth_headers(client))
    assert listed.json()["data"]["total"] == 1
    notice_id = listed.json()["data"]["items"][0]["id"]
    assert listed.json()["data"]["items"][0]["biz_type_label"] == ""

    read = await client.post(f"/api/v1/notice/{notice_id}/read", headers=auth_headers(client))
    assert read.status_code == 200, read.text
    assert read.json()["data"]["changed"] is True


async def test_api_rejects_user_without_agent_menu(client: AsyncClient, seeded: None) -> None:
    await login(client, "wh01")  # 仓管没有 agent:task
    response = await client.get("/api/v1/agent/tasks", headers=auth_headers(client))
    assert response.status_code == 403
