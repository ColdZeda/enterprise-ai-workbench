"""重灌知识库种子语料：清空 `kb_*` 两张表，再按正确分类逐篇上传。

为什么要走 HTTP 上传而不是直接写库：入库是**两段式**的（落库 → 调模型算向量 → 回写），
直接 INSERT 会得到一堆没有向量的切片，问答永远召回不到。

前置：后端必须在跑（默认 `http://127.0.0.1:8000`）。
标题由后端从文档 H1 派生；分类按文件名映射到五类之一。

用法：
    cd backend
    uv run python scripts/kb_reseed.py
    uv run python scripts/kb_reseed.py --base http://127.0.0.1:8001/api/v1
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

# 直接 `uv run python scripts/kb_reseed.py` 也能跑（否则 sys.path[0] 是 scripts/）
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
from app.core.db import dispose_engine, session_scope
from app.seed import DEMO_PASSWORD
from sqlalchemy import text

DEFAULT_BASE = "http://127.0.0.1:8000/api/v1"
REPO = Path(__file__).resolve().parents[2]
SEED = REPO / "seed" / "kb"

CATEGORY = {
    "01-purchase-policy": "policy",
    "02-inventory-finance": "policy",
    "03-purchase-flow": "flow",
    "04-reversal-flow": "flow",
    "05-masterdata": "master",
    "06-ai-workbench-manual": "manual",
}


async def _clear() -> None:
    async with session_scope() as session:
        await session.execute(text("TRUNCATE kb_chunk, kb_document RESTART IDENTITY CASCADE"))


async def _upload(base: str) -> int:
    async with httpx.AsyncClient(base_url=base, timeout=300) as client:
        login = await client.post(
            "/auth/login", json={"username": "admin", "password": DEMO_PASSWORD}
        )
        if login.status_code != 200:
            print("登录失败：", login.status_code, login.text[:200])
            return 1
        headers = {"X-CSRF-Token": client.cookies.get("eaw_csrf") or ""}

        for path in sorted(SEED.glob("*.md")):
            files = {"file": (path.name, path.read_bytes(), "text/markdown")}
            data = {
                "title": "",
                "category": CATEGORY.get(path.stem, "other"),
                "perm_scope": "all",
            }
            response = await client.post("/kb/documents", files=files, data=data, headers=headers)
            if response.status_code != 200:
                print("上传失败：", path.name, response.status_code, response.text[:200])
                return 1
            doc = response.json()["data"]["document"]
            print(
                f"{doc['title']:16s} 分类={doc['category_label']:4s} "
                f"切片={doc['chunk_count']:3d} 状态={doc['vector_status']}"
            )
    return 0


async def _run(base: str) -> int:
    try:
        await _clear()
        print("已清空 kb 表，开始逐篇上传（向量化在本机跑，慢是正常的）")
        return await _upload(base)
    finally:
        await dispose_engine()


def main() -> int:
    parser = argparse.ArgumentParser(description="重灌知识库种子语料（需要后端在跑）")
    parser.add_argument("--base", default=DEFAULT_BASE, help="后端 API 前缀")
    args = parser.parse_args()
    return asyncio.run(_run(args.base))


if __name__ == "__main__":
    sys.exit(main())
