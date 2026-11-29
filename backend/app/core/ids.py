"""逗号串工具。

`role_ids` / `menu_codes` 都是逗号串（plan §3.4 保留的取舍）。
这里统一处理，避免各处自己 `split(",")` 出不同的脏数据：
去空格、忽略空段、非法 ID 直接丢、结果去重且保序。
"""

from __future__ import annotations

from collections.abc import Iterable


def parse_id_list(raw: str | None) -> list[int]:
    if not raw:
        return []
    result: list[int] = []
    seen: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            value = int(part)
        except ValueError:
            continue
        if value <= 0 or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def parse_code_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    result: list[str] = []
    seen: set[str] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part or part in seen:
            continue
        seen.add(part)
        result.append(part)
    return result


def join_list(items: Iterable[int | str]) -> str:
    return ",".join(str(item) for item in items)
