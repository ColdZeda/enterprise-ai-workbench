"""智能体搭建（4B）：配置的增改 + 试跑。

**工具不是模型挑的，是人在页面上勾的**：
- 简易形态：`tools` 里每个只读工具按顺序各跑一次，结果拼成事实清单；
- 高级形态：`chain` 里每一步按顺序执行，参数写死在库里。

模型只负责把事实写成一段人话（`gateway.chat`，不传 tools，所以模型没有工具可调）。
这样"AI 直写业务表"在这里仍然无法表达：所有步骤都过 `registry.invoke()`，
未注册 / 没菜单码 / `write` 档一律被拒——**库里被手改也变不成写入通道**。

事务边界照 `services/agent.py`（红线：模型调用不进事务）：

    事务 A：落一条 running 记录 → commit
    只读 + 无事务：按链跑工具（只读，不 commit）；结束后 commit 放掉读事务
    无事务：调模型
    事务 B：回写 steps / output / provider → commit

**高级形态不是 DAG**：没有分支、没有条件、没有环，就是一张有序清单。
"失败就停"是唯一的控制流——这已经够用了，DAG 是参照项目自己也没跑起来的东西。
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import gateway
from app.ai.scenes import Scene, tools_of
from app.ai.tools import registry
from app.ai.tools.base import ToolContext
from app.core.errors import BadRequestError, NotFoundError
from app.core.logging import get_logger
from app.core.principal import Principal
from app.models.agent import (
    MODE_ADVANCED,
    MODE_SIMPLE,
    MODES,
    RECORD_FAILED,
    RECORD_RUNNING,
    RECORD_SUCCESS,
    AgentConfig,
    AgentExecRecord,
)

logger = get_logger(__name__)

# 单次试跑最多跑几步：固定链是给人看的，超过这个数说明有人在当脚本写
MAX_STEPS: Final = 8


# ------------------------------------------------------------------ 工具清单


def allowed_tools() -> list[dict[str, Any]]:
    """搭建页能勾的工具 = `Scene.AGENT_BUILD` 的白名单。

    不在白名单里的工具**连下拉都不出现**，省得用户勾了再报 403。
    """
    specs = registry.all_tools()
    return [
        {
            "name": name,
            "policy": str(specs[name].policy),
            "menu_code": specs[name].menu_code,
            "description": specs[name].description,
            "parameters": specs[name].parameters,
        }
        for name in tools_of(Scene.AGENT_BUILD)
        if name in specs
    ]


def _assert_tools(names: list[str]) -> list[str]:
    allowed = {name for name in tools_of(Scene.AGENT_BUILD)}
    cleaned: list[str] = []
    for name in names:
        if name not in allowed:
            raise BadRequestError(f"这个场景不允许使用工具：{name}")
        if name not in cleaned:
            cleaned.append(name)
    return cleaned


def _assert_chain(chain: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not chain:
        raise BadRequestError("高级智能体至少要有一个步骤")
    if len(chain) > MAX_STEPS:
        raise BadRequestError(f"固定链最多 {MAX_STEPS} 步，收到 {len(chain)} 步")
    cleaned: list[dict[str, Any]] = []
    for index, step in enumerate(chain, start=1):
        if not isinstance(step, dict):
            raise BadRequestError(f"第 {index} 步格式不对")
        tool = str(step.get("tool") or "").strip()
        _assert_tools([tool])
        raw_args = step.get("args")
        if raw_args is None:
            args: dict[str, Any] = {}
        elif isinstance(raw_args, dict):
            args = raw_args
        else:
            raise BadRequestError(f"第 {index} 步的 args 必须是 JSON 对象")
        cleaned.append({"tool": tool, "args": args})
    return cleaned


# ------------------------------------------------------------------ 配置读写


async def list_configs(
    session: AsyncSession,
    *,
    mode: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[AgentConfig], int]:
    statement = select(AgentConfig)
    if mode:
        statement = statement.where(AgentConfig.mode == mode)
    total = (
        await session.execute(select(func.count()).select_from(statement.subquery()))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                statement.order_by(AgentConfig.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), int(total)


async def get_config(session: AsyncSession, config_id: int) -> AgentConfig:
    row = await session.get(AgentConfig, config_id)
    if row is None:
        raise NotFoundError("智能体配置不存在")
    return row


async def _assert_code_free(session: AsyncSession, code: str, *, exclude_id: int | None) -> None:
    statement = select(AgentConfig.id).where(AgentConfig.code == code)
    if exclude_id is not None:
        statement = statement.where(AgentConfig.id != exclude_id)
    if (await session.execute(statement.limit(1))).first() is not None:
        raise BadRequestError(f"编码已被占用：{code}")


async def save_config(
    session: AsyncSession,
    principal: Principal,
    *,
    config_id: int | None,
    code: str,
    name: str,
    mode: str,
    instruction: str,
    tools: list[str],
    chain: list[dict[str, Any]],
    enable: int,
    remark: str | None,
) -> AgentConfig:
    mode = mode.strip()
    if mode not in MODES:
        raise BadRequestError(f"未知形态：{mode}")
    code = code.strip()
    if not code:
        raise BadRequestError("编码不能为空")
    if len(code) > 32:
        raise BadRequestError("编码最多 32 个字符")
    if not instruction.strip():
        raise BadRequestError("指令不能为空")

    clean_tools = _assert_tools(tools)
    clean_chain = _assert_chain(chain) if mode == MODE_ADVANCED else []
    if mode == MODE_SIMPLE and not clean_tools:
        raise BadRequestError("简易智能体至少要勾一个工具，否则它只能凭空说话")

    if config_id is None:
        await _assert_code_free(session, code, exclude_id=None)
        row = AgentConfig(created_by=principal.user_id)
        session.add(row)
    else:
        row = await get_config(session, config_id)
        await _assert_code_free(session, code, exclude_id=row.id)

    row.code = code
    row.name = name.strip()[:64] or code
    row.mode = mode
    row.instruction = instruction.strip()
    row.tools = clean_tools
    row.chain = clean_chain
    row.enable = enable
    row.remark = (remark or "")[:255] or None
    await session.commit()
    await session.refresh(row)
    return row


async def toggle_config(session: AsyncSession, config_id: int, enable: int) -> AgentConfig:
    row = await get_config(session, config_id)
    row.enable = enable
    await session.commit()
    await session.refresh(row)
    return row


# ------------------------------------------------------------------ 试跑


def _summarise(tool: str, data: dict[str, Any]) -> str:
    """把工具返回压成一行人话，进 `steps[].summary`。

    没写在上面的工具走兜底（列出顶层字段数），**不假装懂它的语义**。
    """
    if tool == "query_stock":
        items = data.get("items") or []
        below = data.get("below_safety")
        head = f"低于安全线 {len(items)} 个物料" if below else f"{len(items)} 个物料"
        names = "、".join(str(row.get("code")) for row in items[:3])
        return f"{head}（{names}…）" if names else head
    if tool == "query_supplier":
        return f"{len(data.get('items') or [])} 个供应商"
    if tool == "query_price_history":
        prices = data.get("items") or []
        return f"{data.get('item_code') or '该物料'} 最近 {len(prices)} 次采购价"
    if tool == "query_pending_requests":
        return f"{len(data.get('items') or [])} 张待审批申请"
    return f"返回 {len(data)} 个字段"


def _plan_steps(config: AgentConfig) -> list[dict[str, Any]]:
    if config.mode == MODE_ADVANCED:
        return [dict(step) for step in (config.chain or []) if isinstance(step, dict)]
    return [{"tool": name, "args": {}} for name in (config.tools or [])]


async def run_config(
    session: AsyncSession,
    principal: Principal,
    config: AgentConfig,
    *,
    input_text: str,
) -> AgentExecRecord:
    if not config.enable:
        raise BadRequestError("这个智能体已停用，先启用再试跑")
    text = input_text.strip()
    if not text:
        raise BadRequestError("试跑要填一句输入")

    config_id = config.id
    started = datetime.now(UTC)
    record = AgentExecRecord(
        config_id=config_id,
        config_name=config.name,
        mode=config.mode,
        input_text=text[:2000],
        steps=[],
        status=RECORD_RUNNING,
        created_by=principal.user_id,
        started_at=started,
        cost_ms=0,
    )
    session.add(record)
    await session.flush()
    record_id = record.id

    plan = _plan_steps(config)
    ctx = ToolContext(session=session, principal=principal)
    steps: list[dict[str, Any]] = []
    facts: list[str] = []
    failure: str | None = None
    began = time.perf_counter()

    for index, step in enumerate(plan, start=1):
        name = str(step.get("tool") or "")
        raw_args = step.get("args")
        args: dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}
        step_began = time.perf_counter()
        try:
            data = await registry.invoke(name, args, ctx, scene=Scene.AGENT_BUILD)
        except Exception as exc:  # 未注册 / 无权限 / 工具自己报错，都算这一步失败
            steps.append(
                {
                    "seq": index,
                    "tool": name,
                    "args": args,
                    "ok": False,
                    "cost_ms": int((time.perf_counter() - step_began) * 1000),
                    "summary": None,
                    "error": str(exc)[:300],
                }
            )
            failure = f"第 {index} 步 {name} 失败：{exc}"
            break
        summary = _summarise(name, data)
        steps.append(
            {
                "seq": index,
                "tool": name,
                "args": args,
                "ok": True,
                "cost_ms": int((time.perf_counter() - step_began) * 1000),
                "summary": summary,
                "error": None,
            }
        )
        facts.append(f"{index}. {name}：{summary}")

    # 放掉读事务再调模型（红线 §1.12）
    await session.commit()

    result = await gateway.chat(
        scene=Scene.AGENT_BUILD,
        messages=[
            {"role": "system", "content": config.instruction},
            {
                "role": "user",
                "content": text + "\n\n【系统查到的结果】\n" + ("\n".join(facts) or "（没有结果）"),
            },
        ],
    )

    body_lines = facts or ["（这一步没有可执行的内容）"]
    if failure:
        body_lines.insert(0, f"执行中断：{failure}")
    body = "\n".join(body_lines)
    if result.content:
        body = f"{body}\n\nAI 摘要：{result.content}"

    fresh = await session.get(AgentExecRecord, record_id)
    if fresh is None:  # pragma: no cover - 并发删除
        raise NotFoundError("执行记录已被删除")
    fresh.steps = steps
    fresh.output = body[:8000]
    fresh.status = RECORD_FAILED if failure else RECORD_SUCCESS
    fresh.provider = result.provider
    fresh.fallback_reason = result.fallback_reason
    fresh.cost_ms = int((time.perf_counter() - began) * 1000)
    fresh.finished_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(fresh)
    logger.info(
        "智能体试跑 config=%s steps=%d status=%s provider=%s",
        config_id,
        len(steps),
        fresh.status,
        fresh.provider,
    )
    return fresh


async def list_records(
    session: AsyncSession,
    *,
    config_id: int | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[AgentExecRecord], int]:
    statement = select(AgentExecRecord)
    if config_id is not None:
        statement = statement.where(AgentExecRecord.config_id == config_id)
    if status:
        statement = statement.where(AgentExecRecord.status == status)
    total = (
        await session.execute(select(func.count()).select_from(statement.subquery()))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                statement.order_by(AgentExecRecord.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), int(total)
