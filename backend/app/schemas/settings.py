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


class AiGroupOut(BaseModel):
    """一组模型接入的回显。**密钥只有掩码，永远不回传明文**（D-029）。

    页面值和 `.env` 值**分开给**（D-039）：`base_url` / `model` 是页面自己填的（输入框回显它，
    没填就是空框），`env_*` 是 `.env` 那一份（页面空着时显示成"跟随 .env：xxx"）。
    一行算不算就绪看 `ready`——它按**真正在跑的那份**算，不是"页面填全了没有"。
    """

    kind: str
    label: str
    base_url: str | None
    model: str | None
    api_key_set: bool
    api_key_masked: str | None
    # 有密文但解不开 = 换过 EAW_SECRET_KEY，页面要提示"重新填写"
    undecryptable: bool
    ready: bool
    # `.env` 一侧：端点 / 云端模型名 / 有没有密钥（密钥只给布尔）
    env_base_url: str | None
    env_model: str | None
    env_key_set: bool
    # 生效密钥从哪来：page=这组自己的 / embed_page=沿用页面向量组 /
    # env=环境变量 / embed_env=沿用 .env 向量那组 / none=都没有
    key_from: str
    # 这一行的值从哪来：page / env / page+env / none
    source: str


class AiSecretsOut(BaseModel):
    groups: list[AiGroupOut]
    # 向量维度是**表结构级约束**（vector(1024)），页面只读
    embed_dim: int


class AiGroupIn(BaseModel):
    """一组的入参。**空字符串 = 不动这一项**（尤其是 api_key：留空要保住原来的）。"""

    base_url: str = Field(default="", max_length=500)
    api_key: str = Field(default="", max_length=500)
    model: str = Field(default="", max_length=64)


class AiSecretsIn(BaseModel):
    llm: AiGroupIn = Field(default_factory=AiGroupIn)
    embed: AiGroupIn = Field(default_factory=AiGroupIn)
    rerank: AiGroupIn = Field(default_factory=AiGroupIn)


class AiProbeIn(BaseModel):
    """连通性测试。`base_url` / `api_key` / `model` 留空就用已保存的值（先测再存也支持）。"""

    kind: Literal["llm", "embed", "rerank"]
    base_url: str = Field(default="", max_length=500)
    api_key: str = Field(default="", max_length=500)
    model: str = Field(default="", max_length=64)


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
