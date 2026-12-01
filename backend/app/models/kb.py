"""知识库：文档主表与切片表。

三条设计取舍，写在这里免得后面忘：

1. **切片只存 `section_path`，不存"页码 + 段落号"两套定位**。页码只对 PDF 有意义，
   markdown 没有页的概念；用"章节路径"统一表达"这段出自哪里"，引用展开时才定位得到。
   md / txt / docx 的 `section_path` 是标题链，PDF 是"第 N 页"。
2. **`embedding_model` 跟着每块存**。换向量模型必须整库重灌，靠这一列把新旧向量隔离开——
   不同模型的向量空间不可比，混检等于随机。
3. **`vector(1024)` 是硬约束**，写在 DDL 里而不是配置里；换 512 / 768 维模型要新迁移。
   当前 1024 是 `bge-m3` / `bge-large-zh-v1.5` / `text-embedding-v3` 的共同维度。

> 注意：本文件把 `sqlalchemy.text` 别名成 `sa_text`，因为 `KbChunk.text` 是列名，
> 会遮蔽同名函数（踩过：`TypeError: 'MappedColumn' object is not callable`）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Final

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import (
    text as sa_text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import EnterpriseScopedMixin, TimestampMixin

# ---- 文档分类（参照项目分五大库，这里收缩成我们的四类 + 其他）----
CATEGORY_POLICY: Final = "policy"  # 制度
CATEGORY_FLOW: Final = "flow"  # 流程
CATEGORY_MASTER: Final = "master"  # 主数据说明
CATEGORY_MANUAL: Final = "manual"  # 系统手册
CATEGORY_OTHER: Final = "other"

CATEGORY_LABELS: Final[dict[str, str]] = {
    CATEGORY_POLICY: "制度",
    CATEGORY_FLOW: "流程",
    CATEGORY_MASTER: "主数据",
    CATEGORY_MANUAL: "手册",
    CATEGORY_OTHER: "其他",
}

# ---- 向量化状态 ----
# 0 待向量化（含"正在重灌"）/ 1 完成 / 2 失败 / 3 未启用（当前档位是 off，从没算过）
# 3 只在**入库时就没启用**的情况下写入；切档**不回改**历史 1，
# 因为旧向量还在，切回同一模型可以直接复用（D-028）。
VECTOR_PENDING: Final = 0
VECTOR_DONE: Final = 1
VECTOR_FAILED: Final = 2
VECTOR_DISABLED: Final = 3

# ---- 文档可见范围（文档没有"本人"这一档，和业务表的 3/2/1 不是一套）----
PERM_ALL: Final = "all"
PERM_DEPT: Final = "dept"
PERM_ROLE: Final = "role"

EMBEDDING_DIM: Final = 1024


class KbDocument(Base, TimestampMixin, EnterpriseScopedMixin):
    __tablename__ = "kb_document"
    __table_args__ = (
        UniqueConstraint("enterprise_id", "title", "version", name="uq_kb_document_title_version"),
        CheckConstraint(
            "category IN ('policy', 'flow', 'master', 'manual', 'other')", name="category_valid"
        ),
        CheckConstraint("vector_status IN (0, 1, 2, 3)", name="vector_status_valid"),
        CheckConstraint("perm_scope IN ('all', 'dept', 'role')", name="perm_scope_valid"),
        CheckConstraint("version >= 1", name="version_positive"),
        Index("ix_kb_document_ent_status", "enterprise_id", "vector_status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    category: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default=sa_text("'other'")
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source_name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=sa_text("'md'")
    )
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=sa_text("0"))
    # 解析后的全文。存一份是为了"重新切片 / 重新向量化"不用再解析原文件
    content: Mapped[str] = mapped_column(Text, nullable=False, server_default=sa_text("''"))
    content_hash: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default=sa_text("''")
    )
    # 0 待向量化（含"正在重灌"）/ 1 完成 / 2 失败 / 3 未启用；失败原因存 vector_error，前端直接显示
    vector_status: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=sa_text("0")
    )
    vector_error: Mapped[str | None] = mapped_column(String(255))
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("0"))
    perm_scope: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=sa_text("'all'")
    )
    perm_targets: Mapped[list[int]] = mapped_column(
        JSONB, nullable=False, server_default=sa_text("'[]'::jsonb")
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("1"))
    # 同名文档只有最新版 is_current=true，旧版置 false 且只读（版本恢复用）
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=sa_text("true")
    )
    created_by: Mapped[int | None] = mapped_column(BigInteger)


class KbChunk(Base, TimestampMixin, EnterpriseScopedMixin):
    __tablename__ = "kb_chunk"
    __table_args__ = (
        UniqueConstraint("doc_id", "ordinal", name="uq_kb_chunk_doc_ordinal"),
        CheckConstraint("ordinal >= 0", name="ordinal_not_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    doc_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("kb_document.id", ondelete="CASCADE"), nullable=False
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    # md / txt / docx 是"一级标题 > 二级标题"，PDF 是"第 N 页"
    section_path: Mapped[str] = mapped_column(
        String(512), nullable=False, server_default=sa_text("''")
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    embedding_model: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default=sa_text("''")
    )
    embedded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KbChatHistory(Base, TimestampMixin, EnterpriseScopedMixin):
    """一次问答的历史记录。

    **用户只能看自己的**（`user_id` 进 WHERE），不做"管理员看全员"——
    问答里会出现供应商报价与制度原文，多一个口子就多一次解释。

    存 `hits` 是为了回答"当时为什么这么答"：命中块 id、文档标题、章节路径、分数。
    不存命中的**原文全文**（`kb_chunk` 里有，按 id 回查即可），避免同一段话存两遍。
    """

    __tablename__ = "kb_chat_history"
    __table_args__ = (
        Index("ix_kb_chat_history_ent_user", "enterprise_id", "user_id", "created_at"),
        CheckConstraint("rejected IN (true, false)", name="rejected_bool"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str | None] = mapped_column(Text)
    # true = 拒答（没命中 / 分数低于阈值）；reason 记 no_hits / low_score
    rejected: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text("false"))
    reason: Mapped[str | None] = mapped_column(String(32))
    threshold: Mapped[float | None] = mapped_column(Float)
    # [{chunk_id, doc_id, title, section_path, score}]
    hits: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=sa_text("'[]'::jsonb")
    )
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("0"))
    provider: Mapped[str | None] = mapped_column(String(16))
    fallback_reason: Mapped[str | None] = mapped_column(String(64))
    cost_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("0"))
