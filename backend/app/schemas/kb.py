"""知识库接口的出入参。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.models.kb import CATEGORY_LABELS


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    category: str
    source_name: str
    content_type: str
    file_size: int
    vector_status: int
    vector_error: str | None
    chunk_count: int
    perm_scope: str
    perm_targets: list[int]
    version: int
    is_current: bool
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def category_label(self) -> str:
        return CATEGORY_LABELS.get(self.category, self.category)


class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ordinal: int
    section_path: str
    text: str
    embedding_model: str

    @computed_field  # type: ignore[prop-decorator]
    @property
    def embedded(self) -> bool:
        return bool(self.embedding_model)


class DocumentDetailOut(DocumentOut):
    chunks: list[ChunkOut] = []


class VersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    version: int
    is_current: bool
    chunk_count: int
    vector_status: int
    created_at: datetime


class UploadResultOut(BaseModel):
    document: DocumentOut
    created_new_version: bool


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=200)


class HitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    chunk_id: int
    doc_id: int
    doc_title: str
    section_path: str
    text: str
    score: float


class AnswerOut(BaseModel):
    question: str
    answer: str | None
    rejected: bool
    reason: str | None
    degraded: list[str]
    hits: list[HitOut]
    threshold: float


class KbHistoryOut(BaseModel):
    """问答历史。`hits` 里**没有原文**：只留 id / 标题 / 章节 / 分数，
    要看原文按 `chunk_id` 回查 `kb_chunk`——同一段话不在两处存。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    question: str
    answer: str | None
    rejected: bool
    reason: str | None
    threshold: float | None
    hits: list[dict[str, Any]]
    hit_count: int
    provider: str | None
    fallback_reason: str | None
    cost_ms: int
    created_at: datetime
