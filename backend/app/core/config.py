"""应用配置：单一入口，分层（dev / prod），并在启动前做硬校验。

原则：
- 只读一次（`get_settings()` 带缓存），不要在业务代码里反复构造。
- 危险配置（默认密钥、SQLite、非 UTC 库）**启动即失败**，不做运行期兜底。
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# dev 占位密钥：prod 下出现同名值视为配置错误
DEV_SECRET_PLACEHOLDER = "dev-only-insecure-secret-key-do-not-use-in-prod"

# 生产密钥的最小长度（HS256 至少 32 字节）
MIN_PROD_SECRET_LEN = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="EAW_",
        env_file=(".env",),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---- 基础 ----
    app_name: str = "企业 AI 工作台"
    app_env: Literal["dev", "prod"] = "dev"
    debug: bool = False
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"

    # ---- 数据库（PostgreSQL 唯一，无 SQLite 降级）----
    database_url: str = "postgresql+asyncpg://eaw:eaw@localhost:5432/eaw"
    db_echo: bool = False
    db_pool_size: int = Field(default=10, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=50)
    db_pool_timeout: float = Field(default=30.0, gt=0)

    # ---- 认证 ----
    secret_key: str = DEV_SECRET_PLACEHOLDER
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_issuer: str = "enterprise-ai-workbench"
    jwt_audience: str = "eaw-web"
    access_token_ttl_minutes: int = Field(default=120, ge=5, le=1440)
    refresh_token_ttl_days: int = Field(default=7, ge=1, le=30)

    # ---- 业务时区（DB 存 UTC，业务日按此换算）----
    business_timezone: str = "Asia/Shanghai"

    # ---- 派生属性 ----
    @property
    def is_prod(self) -> bool:
        return self.app_env == "prod"

    @property
    def cookie_secure(self) -> bool:
        """prod 走 HTTPS，Cookie 必须 Secure；dev 走 http://localhost 只能是 False。"""
        return self.is_prod

    @property
    def docs_enabled(self) -> bool:
        """生产关闭 /docs、/redoc、/openapi.json。"""
        return not self.is_prod

    # ---- 校验 ----
    @model_validator(mode="after")
    def _check(self) -> Settings:
        if not self.database_url.startswith("postgresql+asyncpg://"):
            raise ValueError(
                "EAW_DATABASE_URL 必须 postgresql+asyncpg:// 开头；"
                "本项目唯一存储是 PostgreSQL（plan §2.1）"
            )
        if self.is_prod:
            if (
                self.secret_key == DEV_SECRET_PLACEHOLDER
                or len(self.secret_key) < MIN_PROD_SECRET_LEN
            ):
                raise ValueError(
                    "生产环境 EAW_SECRET_KEY 必须覆盖且长度 "
                    f">= {MIN_PROD_SECRET_LEN}（当前是 dev 占位值或过短）"
                )
        try:
            ZoneInfo(self.business_timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(
                f"EAW_BUSINESS_TIMEZONE 不是合法时区：{self.business_timezone}"
            ) from exc
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    """仅供测试使用：改完环境变量后重新读取。"""
    get_settings.cache_clear()
