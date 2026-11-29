"""认证业务规则：登录、退出、改密、失败限流。

限流是**进程内内存**实现，够单实例开发与演示用。它的边界要说清楚：
进程重启即清零、多副本之间不共享。生产多副本要换 Redis —— 但现在不引入，
因为 2C2G 单机部署下它是真的够用，加了反而是负债（见 plan-changes D-004 备注）。
"""

from __future__ import annotations

import time
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ForbiddenError, RateLimitedError, UnauthorizedError
from app.core.logging import get_logger
from app.core.security import hash_password, verify_password
from app.models.base import STATUS_ENABLED
from app.models.org import User

logger = get_logger(__name__)

# 同 (用户名, IP) 连续失败 5 次锁 5 分钟
MAX_FAILURES = 5
LOCK_SECONDS = 300.0

_failures: dict[str, list[float]] = {}


def _bucket(username: str, client_ip: str) -> str:
    return f"{username.lower()}@{client_ip}"


def _prune(timestamps: list[float], now: float) -> list[float]:
    return [t for t in timestamps if now - t < LOCK_SECONDS]


def check_not_locked(username: str, client_ip: str) -> None:
    key = _bucket(username, client_ip)
    now = time.monotonic()
    recent = _prune(_failures.get(key, []), now)
    if recent:
        _failures[key] = recent
    else:
        _failures.pop(key, None)
    if len(recent) >= MAX_FAILURES:
        wait = int(LOCK_SECONDS - (now - recent[0])) + 1
        raise RateLimitedError(f"登录失败次数过多，请 {wait} 秒后再试")


def record_failure(username: str, client_ip: str) -> None:
    key = _bucket(username, client_ip)
    _failures.setdefault(key, []).append(time.monotonic())


def clear_failures(username: str, client_ip: str) -> None:
    _failures.pop(_bucket(username, client_ip), None)


def reset_throttle() -> None:
    """仅供测试：清空限流状态。"""
    _failures.clear()


async def authenticate(
    session: AsyncSession, *, username: str, password: str, client_ip: str
) -> User:
    check_not_locked(username, client_ip)

    result = await session.execute(select(User).where(User.username == username))
    user = result.scalar_one_or_none()

    # 用户不存在与口令错误返回同一句话：不给账号枚举留信号
    if user is None or not verify_password(password, user.password_hash):
        record_failure(username, client_ip)
        raise UnauthorizedError("用户名或口令错误")
    if user.status != STATUS_ENABLED:
        raise ForbiddenError("账号已被禁用，请联系管理员")

    clear_failures(username, client_ip)
    user.last_login_at = datetime.now(UTC)
    await session.commit()
    logger.info("登录成功 user_id=%s", user.id)
    return user


async def revoke_sessions(session: AsyncSession, user: User) -> None:
    """让该用户已签发的全部令牌失效（退出、改密、禁用都走这里）。"""
    user.token_version += 1
    await session.commit()


async def change_password(
    session: AsyncSession, user: User, *, old_password: str, new_password: str
) -> None:
    if not verify_password(old_password, user.password_hash):
        raise UnauthorizedError("原口令不正确")
    if verify_password(new_password, user.password_hash):
        raise ForbiddenError("新口令不能与原口令相同")
    user.password_hash = hash_password(new_password)
    # 改密必须踢掉所有旧会话，否则被盗令牌仍然有效
    user.token_version += 1
    await session.commit()
    logger.info("改密成功 user_id=%s", user.id)
