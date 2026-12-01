"""`vector_status` 加第 4 档"未启用" + `sys_config.is_secret`。

**为什么加第 4 档**（`plan-changes.md` D-028）：4D 部署到服务器后，所有文档都显示红色
"向量化失败"，实际原因是 `EAW_EMBED_PROVIDER=off`——**设计如此，不是失败**。
把"没启用"混进"失败"里，看的人只会得出"这功能坏了"的结论。

`3` 只给**从未向量化过**的文档（入库时档位就是 off）。切档**不回改**历史的 `1 完成`：
旧向量还在，切回同一模型可以直接复用，改成 `3` 反而是丢信息。

**同样的迁移里带一列 `sys_config.is_secret`**：期四补丁 D 要把模型密钥加密存库
（D-029），列先建好，省一次迁移与一次 down/up 演练。

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 约束名必须过 `op.f()`：模型的命名约定是 `ck_<表>_<名>`，
# 传裸名会被**再加一次前缀**（`ck_kb_document_ck_kb_document_...`）——踩过。
CHECK_NAME = "ck_kb_document_vector_status_valid"


def upgrade() -> None:
    # 1) kb_document.vector_status：0/1/2 → 0/1/2/3
    op.drop_constraint(op.f(CHECK_NAME), "kb_document", type_="check")
    op.create_check_constraint(
        op.f(CHECK_NAME),
        "kb_document",
        "vector_status IN (0, 1, 2, 3)",
    )

    # 2) sys_config.is_secret：密钥类配置只回显尾号，值以密文存（D 落地后启用）
    op.add_column(
        "sys_config",
        sa.Column(
            "is_secret",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    # 先降级数据再收紧约束：库里真有 3 的话，直接建回三值 CHECK 会失败。
    # 退回 2（失败）而不是 0（待处理）：0 会让下一次扫描以为"还没算过"，
    # 而 2 至少保留"这条需要人工看一眼"的语义。
    op.execute("UPDATE kb_document SET vector_status = 2 WHERE vector_status = 3")
    op.drop_constraint(op.f(CHECK_NAME), "kb_document", type_="check")
    op.create_check_constraint(
        op.f(CHECK_NAME),
        "kb_document",
        "vector_status IN (0, 1, 2)",
    )

    op.drop_column("sys_config", "is_secret")
