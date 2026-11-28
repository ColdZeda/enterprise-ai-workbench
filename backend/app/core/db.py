"""数据库：异步引擎、会话、Base、命名约定。

两条硬规矩（plan §7 期一）：
1. `expire_on_commit=False`：commit 之后还要读对象属性，不让它触发隐式 IO。
2. `lazy="raise"`：默认禁止隐式懒加载——异步下隐式 IO 会炸，早炸比晚炸好。
   需要关联数据时显式 `selectinload()` / `joinedload()`。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.orm import relationship as _sa_relationship

from app.core.config import get_settings

# 约束命名约定：迁移里 diff 稳定、downgrade 能按名字删。
NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def relationship(*args: Any, **kwargs: Any) -> Any:
    """`sqlalchemy.orm.relationship` 的包装：默认 `lazy="raise"`。模型里请用这个。"""
    kwargs.setdefault("lazy", "raise")
    return _sa_relationship(*args, **kwargs)


_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_async_engine(
            settings.database_url,
            echo=settings.db_echo,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
            pool_pre_ping=True,
            connect_args={
                # 会话时区固定 UTC，业务日换算在应用层做（plan §3.3）
                "server_settings": {"timezone": "UTC", "application_name": "eaw-api"},
                "timeout": 10,
            },
        )
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _sessionmaker
    if _sessionmaker is None:
        _sessionmaker = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _sessionmaker


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI 依赖：请求级会话。异常时回滚，不留半截事务。"""
    async with get_sessionmaker()() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """脚本 / 后台任务用的会话：正常结束自动 commit，异常自动 rollback。"""
    async with get_sessionmaker()() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def dispose_engine() -> None:
    """应用关闭时释放连接池。测试里也用它收尾，避免 loop 关闭时报未回收连接。"""
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _sessionmaker = None
