"""系统配置的读写，以及"配置改了到底谁在听"。

配置项分两种，页面和文档都要区分清楚：

1. **真的被代码读的**：`purchase.approval_threshold`（二级审批金额门槛）、
   `demo.banner`（工作台横幅文案）。改了**下一次请求就生效**——进程内缓存 60 秒，
   写配置时清缓存，因此不需要重启。
2. **预留键**：允许存、允许改，但页面要靠 `remark` 说明"还没接进去"。
   宁可空着让人看见，也不要种一堆看起来有用、实际没人读的键。

`get_*` 一律带 default：**配置表坏了、行被删了，都不该让业务起不来。**
"""

from __future__ import annotations

import time
from decimal import Decimal, InvalidOperation
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequestError, NotFoundError
from app.models.system import (
    VALUE_BOOL,
    VALUE_DECIMAL,
    VALUE_INT,
    VALUE_STR,
    OperLog,
    SysConfig,
)
from app.schemas.settings import ConfigUpdateIn

# 单进程缓存：改完配置要等一会儿才生效，比"每次请求都查一遍配置表"划算
CONFIG_CACHE_TTL_SECONDS: Final = 60.0

_cache: dict[str, tuple[float, str | None]] = {}

_TRUE_WORDS: Final = frozenset({"1", "true", "yes", "on"})
_FALSE_WORDS: Final = frozenset({"0", "false", "no", "off"})


def clear_cache() -> None:
    _cache.clear()


async def list_configs(
    session: AsyncSession, *, group_code: str | None = None, include_secret: bool = False
) -> list[SysConfig]:
    """列出配置。**默认不含密钥行**（`is_secret=true`）。

    密钥行只走 `/settings/ai-secrets`（掩码回显）：把密文放进通用参数表，
    等于把一个可以编辑的密文输入框摆在人面前——手改一下就再也解不开了。
    """
    statement = select(SysConfig)
    if not include_secret:
        statement = statement.where(SysConfig.is_secret.is_(False))
    if group_code:
        statement = statement.where(SysConfig.group_code == group_code)
    rows = (
        (await session.execute(statement.order_by(SysConfig.group_code, SysConfig.config_key)))
        .scalars()
        .all()
    )
    return list(rows)


async def get_by_key(session: AsyncSession, key: str) -> SysConfig | None:
    return (
        await session.execute(select(SysConfig).where(SysConfig.config_key == key).limit(1))
    ).scalar_one_or_none()


async def get_raw(session: AsyncSession, key: str) -> str | None:
    cached = _cache.get(key)
    now = time.monotonic()
    if cached and now - cached[0] < CONFIG_CACHE_TTL_SECONDS:
        return cached[1]
    row = await get_by_key(session, key)
    value = row.config_value if row is not None else None
    _cache[key] = (now, value)
    return value


async def get_str(session: AsyncSession, key: str, *, default: str) -> str:
    value = await get_raw(session, key)
    return default if value is None else value


async def get_decimal(session: AsyncSession, key: str, *, default: Decimal) -> Decimal:
    value = await get_raw(session, key)
    if value is None:
        return default
    try:
        return Decimal(value)
    except InvalidOperation:
        # 存坏了就退回默认值：宁可门槛是 5000，也不要因为一个手改坏的字符串让建单报 500
        return default


async def get_int(session: AsyncSession, key: str, *, default: int) -> int:
    value = await get_raw(session, key)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def normalise_value(value_type: str, raw: str, *, name: str) -> str:
    """按 `value_type` 校验并规范化。**不猜类型**：猜错会把 `"false"` 当成真。"""
    text = raw.strip()
    if value_type == VALUE_INT:
        try:
            return str(int(text))
        except ValueError as exc:
            raise BadRequestError(f"「{name}」必须是整数，收到「{raw}」") from exc
    if value_type == VALUE_DECIMAL:
        try:
            return str(Decimal(text))
        except InvalidOperation as exc:
            raise BadRequestError(f"「{name}」必须是数字，收到「{raw}」") from exc
    if value_type == VALUE_BOOL:
        lowered = text.lower()
        if lowered in _TRUE_WORDS:
            return "true"
        if lowered in _FALSE_WORDS:
            return "false"
        raise BadRequestError(f"「{name}」只能是 true / false，收到「{raw}」")
    if value_type == VALUE_STR:
        return raw
    # 库里出现第五种类型说明有人绕过接口改过数据
    raise BadRequestError(f"「{name}」的类型 `{value_type}` 不认识")


async def update_configs(
    session: AsyncSession, *, items: list[ConfigUpdateIn], updated_by: int
) -> list[str]:
    """批量改配置，返回给人看的改动摘要（进 `sys_oper_log.detail`）。"""
    changes: list[str] = []
    for item in items:
        row = await get_by_key(session, item.config_key)
        if row is None:
            raise NotFoundError(f"配置项不存在：{item.config_key}")
        if row.is_secret:
            # 密文只能由「模型接入」那一层写（它知道要加密）；通用入口写进去就是明文/坏密文
            raise BadRequestError(f"「{row.name}」是密钥项，只能在「模型接入」里改")
        new_value = normalise_value(row.value_type, item.config_value, name=row.name)
        if new_value == row.config_value:
            continue
        changes.append(f"{row.name}（{row.config_key}）{row.config_value} → {new_value}")
        row.config_value = new_value
        row.updated_by = updated_by
    if changes:
        # 先清缓存再提交：提交失败最多多重读一次配置表，不会读到旧值
        clear_cache()
    return changes


async def upsert_config(
    session: AsyncSession,
    *,
    key: str,
    value: str,
    value_type: str,
    name: str,
    group_code: str,
    remark: str | None,
    updated_by: int,
    is_secret: bool = False,
) -> bool:
    """写入一条配置，**不存在就建**。返回是否真的改了值（没变返回 False）。

    给"页面上的开关"用（如检索档位）：它写的是几条固定键，但**不能假定种子跑过**——
    `reset_demo` 保留 `sys_config`，可手工清过库、或者老库没这条键时，
    直接报 404 会让用户以为功能坏了。

    `is_secret=True` 只影响**新建**那一次：已有行保持自己的标记，避免一次普通写入
    把密钥行降级成明文行。
    """
    normalised = normalise_value(value_type, value, name=name)
    row = await get_by_key(session, key)
    if row is None:
        session.add(
            SysConfig(
                config_key=key,
                name=name,
                config_value=normalised,
                value_type=value_type,
                group_code=group_code,
                remark=remark,
                updated_by=updated_by,
                is_secret=is_secret,
            )
        )
        clear_cache()
        return True
    if row.config_value == normalised:
        return False
    row.config_value = normalised
    row.updated_by = updated_by
    clear_cache()
    return True


async def list_oper_logs(
    session: AsyncSession,
    *,
    module: str | None = None,
    action: str | None = None,
    user_id: int | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[OperLog], int]:
    statement = select(OperLog)
    if module:
        statement = statement.where(OperLog.module == module)
    if action:
        statement = statement.where(OperLog.action == action)
    if user_id:
        statement = statement.where(OperLog.user_id == user_id)
    total = (
        await session.execute(select(func.count()).select_from(statement.subquery()))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                statement.order_by(OperLog.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), int(total)
