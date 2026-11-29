"""工具策略：`read` / `draft` / `write`。

**`write` 档不实现，构造时就抛异常。** 这不是"先留着以后再说"，
而是让"AI 直写业务表"在类型层面就无法表达——想加这一档必须先改这个文件，
而改这个文件要过 `AGENTS.md` §1 红线评审。

策略由服务端 registry 决定，模型只能从提供的工具里选，**不能指定策略**。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final


class ToolPolicy(StrEnum):
    READ = "read"  # 直接执行，必须做行级数据权限，写 ai_action(execution_status=succeeded)
    DRAFT = "draft"  # 只写 ai_draft，不碰业务表，写 ai_action(review_status=pending)
    WRITE = "write"  # **不实现**


class WritePolicyForbidden(PermissionError):
    """任何试图使用 `write` 档的行为都在这里被拒。"""


# 允许出现在 registry 里的档位。`write` 不在其中。
ALLOWED_POLICIES: Final[frozenset[ToolPolicy]] = frozenset({ToolPolicy.READ, ToolPolicy.DRAFT})


def assert_policy_allowed(policy: ToolPolicy) -> None:
    if policy is ToolPolicy.WRITE:
        raise WritePolicyForbidden(
            "write 档不实现：AI 永不直写业务表（plan §5.2 / AGENTS.md 红线 8-10）"
        )
    if policy not in ALLOWED_POLICIES:
        raise WritePolicyForbidden(f"未注册的策略：{policy}")
