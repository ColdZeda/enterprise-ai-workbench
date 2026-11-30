"""设置页的出入参。"""

from __future__ import annotations

from datetime import datetime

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


class RuntimeOut(BaseModel):
    """模型与环境：**只读**。真值在 `.env`，这里只做回显。

    不做"页面改 provider"——那会让配置出现两个真相来源，而且密钥不该进库。
    """

    app_name: str
    app_env: str
    embed_provider: str
    embed_model: str
    embed_dim: int
    rerank_provider: str
    rerank_model: str
    llm_model: str
    llm_temperature: float
