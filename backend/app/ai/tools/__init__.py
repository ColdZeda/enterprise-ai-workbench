"""工具包。

`registry` 是容器，`read_tools` / `draft_tools` 是内容。
**内容模块必须在这里 import 一次**，注册才会发生（import 副作用，写在注释里以防被"优化"掉）。
"""

from __future__ import annotations

from app.ai.tools import (
    draft_tools,
    read_tools,
    registry,
)

__all__ = ["draft_tools", "read_tools", "registry"]
