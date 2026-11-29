"""`uv run python -m app.seed` 的入口。"""

from __future__ import annotations

import asyncio

from app.seed import main

if __name__ == "__main__":
    asyncio.run(main())
