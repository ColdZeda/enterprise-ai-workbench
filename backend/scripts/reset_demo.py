"""把开发库恢复到干净的演示状态（破坏性操作）。

`app.seed` 只"补缺"：已存在的记录不覆盖、被测试改成负数的库存也不修。
所以跑完 `pytest` 想回到演示状态，需要的是**重置**，不是种子。

这个脚本做四件事：

1. `TRUNCATE` 全部业务表 —— 表清单**从 `Base.metadata` 读**，不手抄。
   手抄清单一定会在加表那天忘掉（AGENTS §5 #3 就是记这个的）。
2. 把所有 `seq_*` 序列归 1，让单号从 `PR-...-0001` 重新开始。
3. 灌演示数据（`seed_demo_data`，含 2 张历史采购单）。
4. 提示重灌知识库（那一步要走 HTTP 上传，脚本不掺和）。

**知识库不会自动恢复**：`kb_*` 表会被清空，需要起后端后跑
`uv run python .scratch/kb_reseed.py`。

用法：
    cd backend
    uv run python scripts/reset_demo.py --yes
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

# 直接 `uv run python scripts/reset_demo.py` 也能跑：把 backend/ 加进 sys.path。
# 否则 sys.path[0] 是 scripts/，`import app` 会失败（kb_reseed.py 就是这么踩的）。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app.models  # noqa: F401 - 必须 import，否则 Base.metadata 里没有业务表
from app.core.config import get_settings
from app.core.db import Base, dispose_engine, session_scope
from app.seed import seed_demo_data
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

SEQUENCE_PATTERN = "seq_%"

# `TRUNCATE` 会把 `sys_config` 一起清掉，但**密钥行（is_secret=true）必须留下**：
# 那是用户在页面上填的模型 key，重灌演示数据不该让人重新填一遍（D-029）。
_SECRET_COLUMNS = (
    "config_key",
    "name",
    "config_value",
    "value_type",
    "group_code",
    "remark",
    "updated_by",
)


async def _snapshot_secrets(session: AsyncSession) -> list[dict[str, object]]:
    columns = ", ".join(_SECRET_COLUMNS)  # 模块常量，不是用户输入
    rows = (
        await session.execute(
            text(f"SELECT {columns} FROM sys_config WHERE is_secret = true")  # noqa: S608
        )
    ).mappings()
    return [dict(row) for row in rows]


async def _restore_secrets(session: AsyncSession, rows: list[dict[str, object]]) -> None:
    columns = ", ".join(_SECRET_COLUMNS)  # 模块常量，不是用户输入
    placeholders = ", ".join(f":{column}" for column in _SECRET_COLUMNS)
    for row in rows:
        await session.execute(
            text(
                f"INSERT INTO sys_config ({columns}, is_secret) "  # noqa: S608
                f"VALUES ({placeholders}, true)"
            ),
            row,
        )


async def _reset(*, with_history: bool) -> dict[str, int]:
    tables = sorted(Base.metadata.tables)
    if not tables:
        raise RuntimeError("Base.metadata 是空的：忘了 import app.models？")

    # 先记下密钥行，清完再写回去
    async with session_scope() as session:
        kept = await _snapshot_secrets(session)

    async with session_scope() as session:
        await session.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
        # 序列不在 TRUNCATE 范围内（没有表归属），单独归 1
        names = (
            (
                await session.execute(
                    text(
                        "SELECT sequencename FROM pg_sequences "
                        "WHERE schemaname = 'public' AND sequencename LIKE :pattern"
                    ),
                    {"pattern": SEQUENCE_PATTERN},
                )
            )
            .scalars()
            .all()
        )
        for name in names:
            await session.execute(text(f"ALTER SEQUENCE {name} RESTART WITH 1"))
        if kept:
            await _restore_secrets(session, kept)
        print(f"已清空 {len(tables)} 张表、重置 {len(names)} 个序列")
        if kept:
            print(f"保留 {len(kept)} 条密钥配置（is_secret=true，重灌不需要重新填 key）")

    async with session_scope() as session:
        counts = await seed_demo_data(session, with_history=with_history)
    print(f"演示数据已写入：{counts}")
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description="重置开发库到干净演示状态（会删数据）")
    parser.add_argument("--yes", action="store_true", help="确实要删，跳过确认")
    parser.add_argument(
        "--no-history",
        action="store_true",
        help="不灌历史采购单（默认灌，演示要看得到应付与流水）",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="在 EAW_APP_ENV=prod 下也执行（**只给演示服务器用**：容器里跑的就是 prod 配置）",
    )
    args = parser.parse_args()

    settings = get_settings()
    if settings.is_prod and not args.force:
        print(
            "拒绝执行：EAW_APP_ENV=prod。这是开发/演示用的重置脚本，不要在生产上跑。\n"
            "演示服务器（容器里就是 prod 配置）确实要重灌，加 --force。"
        )
        return 2
    if settings.is_prod:
        print("注意：prod 配置下强制重置（--force），这会清掉这台机器上的全部业务数据。")
    if not args.yes:
        print("这会删掉开发库里的全部业务数据。确认请加 --yes。")
        return 1

    asyncio.run(_run(with_history=not args.no_history))
    print(
        "\n知识库要另外重灌（走 HTTP 上传，脚本不掺和）：\n"
        "  1) 起后端：uv run uvicorn app.main:app --port 8000\n"
        "  2) 重灌：uv run python scripts/kb_reseed.py"
    )
    return 0


async def _run(*, with_history: bool) -> None:
    try:
        await _reset(with_history=with_history)
    finally:
        await dispose_engine()


if __name__ == "__main__":
    sys.exit(main())
