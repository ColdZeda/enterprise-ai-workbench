"""知识库：文档主表与切片表。

autogenerate 之后人工改了四处：

1. revision 改成可读的 `0004`，文件名改 `0004_kb_tables.py`（别的迁移都这么编）。
2. **补 `import pgvector`**。autogenerate 会把列类型渲染成
   `pgvector.sqlalchemy.vector.VECTOR(dim=1024)`，但不会替你 import，直接跑是 NameError。
3. 给 `embedding` 加 **HNSW 索引**（`vector_cosine_ops`）。现在语料只有几百块、顺序扫也够快，
   但"在空表上建索引"是免费的，等数据多了再补要锁表。
4. downgrade 先删索引再删表，顺序不能反。

`vector(1024)` 是**硬约束不是配置**：换 512 / 768 维模型必须新增迁移 + 全量重灌，
不能只改 `EAW_EMBED_DIM`——那样插入直接报维度不匹配。

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import pgvector
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "kb_document",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column(
            "category", sa.String(length=32), server_default=sa.text("'other'"), nullable=False
        ),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("source_name", sa.String(length=255), nullable=False),
        sa.Column(
            "content_type", sa.String(length=16), server_default=sa.text("'md'"), nullable=False
        ),
        sa.Column("file_size", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("content", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "content_hash", sa.String(length=64), server_default=sa.text("''"), nullable=False
        ),
        sa.Column("vector_status", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("vector_error", sa.String(length=255), nullable=True),
        sa.Column("chunk_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "perm_scope", sa.String(length=16), server_default=sa.text("'all'"), nullable=False
        ),
        sa.Column(
            "perm_targets",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("is_current", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("enterprise_id", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint(
            "category IN ('policy', 'flow', 'master', 'manual', 'other')",
            name=op.f("ck_kb_document_category_valid"),
        ),
        sa.CheckConstraint(
            "perm_scope IN ('all', 'dept', 'role')", name=op.f("ck_kb_document_perm_scope_valid")
        ),
        sa.CheckConstraint(
            "vector_status IN (0, 1, 2)", name=op.f("ck_kb_document_vector_status_valid")
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_kb_document_version_positive")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_kb_document")),
        sa.UniqueConstraint(
            "enterprise_id", "title", "version", name="uq_kb_document_title_version"
        ),
    )
    op.create_index(
        "ix_kb_document_ent_status", "kb_document", ["enterprise_id", "vector_status"], unique=False
    )
    op.create_index(
        op.f("ix_kb_document_enterprise_id"), "kb_document", ["enterprise_id"], unique=False
    )

    op.create_table(
        "kb_chunk",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("doc_id", sa.BigInteger(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column(
            "section_path", sa.String(length=512), server_default=sa.text("''"), nullable=False
        ),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.vector.VECTOR(dim=1024), nullable=True),
        sa.Column(
            "embedding_model", sa.String(length=64), server_default=sa.text("''"), nullable=False
        ),
        sa.Column("embedded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("enterprise_id", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint("ordinal >= 0", name=op.f("ck_kb_chunk_ordinal_not_negative")),
        sa.ForeignKeyConstraint(
            ["doc_id"],
            ["kb_document.id"],
            name=op.f("fk_kb_chunk_doc_id_kb_document"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_kb_chunk")),
        sa.UniqueConstraint("doc_id", "ordinal", name="uq_kb_chunk_doc_ordinal"),
    )
    op.create_index(op.f("ix_kb_chunk_enterprise_id"), "kb_chunk", ["enterprise_id"], unique=False)
    # 余弦距离索引：检索用 `embedding <=> :query`，和 `vector_cosine_ops` 对应
    op.execute(
        "CREATE INDEX ix_kb_chunk_embedding_hnsw "
        "ON kb_chunk USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_kb_chunk_embedding_hnsw")
    op.drop_index(op.f("ix_kb_chunk_enterprise_id"), table_name="kb_chunk")
    op.drop_table("kb_chunk")
    op.drop_index(op.f("ix_kb_document_enterprise_id"), table_name="kb_document")
    op.drop_index("ix_kb_document_ent_status", table_name="kb_document")
    op.drop_table("kb_document")
