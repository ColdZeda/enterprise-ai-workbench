"""设置页的出入参。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.models.system import GROUP_LABELS


class ConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    config_key: str
    name: str
    config_value: str
    value_type: str
    group_code: str
    remark: str | None
    updated_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def group_label(self) -> str:
        return GROUP_LABELS.get(self.group_code, self.group_code)


class ConfigUpdateIn(BaseModel):
    """改一条配置。值一律是字符串，类型由库里那条记录的 `value_type` 决定。"""

    config_key: str = Field(min_length=1, max_length=64)
    config_value: str = Field(max_length=2000)


class ConfigBatchIn(BaseModel):
    """一次改多条：页面上是"改完一串再保存"，逐条请求会让半改状态暴露给前端。"""

    items: list[ConfigUpdateIn] = Field(min_length=1, max_length=50)


class OperLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trace_id: str | None
    user_id: int
    username: str
    module: str
    action: str
    method: str
    path: str
    target_type: str | None
    target_id: int | None
    detail: str | None
    ip: str | None
    status_code: int
    duration_ms: int
    created_at: datetime


class ProviderSlotOut(BaseModel):
    """一档检索 provider 的解析结果：**当前生效 + 来源 + 为什么**。

    `degraded=True` 表示生效值与要的那一档不一致（页面标黄），原因在 `ready_reason`。
    """

    choice: str
    page_value: str | None
    effective: str
    source: str
    available: bool
    ready_reason: str | None
    model: str
    degraded: bool


class VectorStatsOut(BaseModel):
    """文档向量化状态分布，按**当前生效指纹**判定"过期"。

    `stale` 是"向量还在、但算它的模型与现在这档不一致"的篇数——这些块不参与检索，
    要重灌才能用（见期四补丁 D-028）。`fingerprint=None` 说明当前是 off 档，无从比对。
    """

    fingerprint: str | None
    total: int
    done: int
    stale: int
    failed: int
    pending: int
    unavailable: int


class KbProvidersIn(BaseModel):
    """页面切档。**空字符串 = 不覆盖 `.env`**（回到"只信环境变量"的老行为）。"""

    embed_provider: Literal["", "local", "remote", "off"] = ""
    rerank_provider: Literal["", "local", "remote", "off"] = ""
    fallback: bool = True


class RuntimeOut(BaseModel):
    """模型与检索环境。

    期四补丁之前这里写的是"只读、真值只在 `.env`"；现在页面可以改（D-025 反转了 4A 的决定），
    所以本模型同时给出**两个真相**：`.env` 的原值（`*_provider`）与页面设置解析后的生效值
    （`embed` / `rerank`）。页面显示的是生效值 + 来源，改 `.env` 没反应的人看这里就知道为什么。
    """

    app_name: str
    app_env: str
    # 生效值（与 embed.effective / rerank.effective 相同，保留旧字段面向前端兼容）
    embed_provider: str
    embed_model: str
    embed_dim: int
    rerank_provider: str
    rerank_model: str
    llm_model: str
    llm_temperature: float
    # 新增：来源与原因、向量统计
    embed: ProviderSlotOut
    rerank: ProviderSlotOut
    fallback: bool
    vector: VectorStatsOut
