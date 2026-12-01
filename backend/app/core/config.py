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

    # **只给演示机用**：没有域名与证书时，prod 模式跑在 http 上会把登录打死
    # （`__Host-` 前缀强制 Secure，浏览器拒绝在 http 上回传 Cookie）。
    # 置 true 的副作用是把 Cookie 前缀与 Secure 一起去掉——有 TLS 的机器永远别开。
    insecure_http: bool = False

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

    # ---- 模型（OpenAI 兼容端点）。留空即走确定性规则降级，演示动线不变 ----
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    llm_max_tokens: int = Field(default=800, ge=1, le=8192)
    llm_temperature: float = Field(default=0.2, ge=0, le=2)

    # ---- AI 运行预算（plan §5.1：单次最多 6 轮工具调用、总超时 30s）----
    ai_max_tool_rounds: int = Field(default=6, ge=1, le=12)
    ai_run_timeout_seconds: int = Field(default=30, ge=5, le=300)

    # ---- 知识库：向量化 ----
    # local  = 进程内 sentence-transformers（要 `uv sync --extra embed`）
    # remote = OpenAI 兼容的 /embeddings
    # off    = 纯关键词检索（默认；CI 与没有模型的机器都能跑）
    embed_provider: Literal["local", "remote", "off"] = "off"
    embed_model: str = "bge-m3"
    # 维度是**表结构级约束**（kb_chunk.embedding 是 vector(N)），换维度要迁移 + 全量重灌。
    # 1024 是 bge-m3 / bge-large-zh-v1.5 / text-embedding-v3 的共同维度。
    embed_dim: int = Field(default=1024, ge=64, le=4096)
    embed_device: str = "cuda"
    # local 档的权重目录；留空则按模型名交给 HuggingFace 解析
    embed_local_path: str | None = None
    embed_base_url: str | None = None
    embed_api_key: str | None = None
    # **云端档的模型名**。本地档用 `embed_model`，云端档用这个——两者是不同的模型名，
    # 共用一个字段会让"切到 local 时页面显示 qwen"这种事发生（2026-12-02 就是被这么坑的）。
    # 留空 = 沿用 `embed_model`（老配置不至于炸）。
    embed_remote_model: str | None = None
    embed_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    # 单次请求塞几段文本。**默认 10**：百炼的同步 `/embeddings` 一次最多 10 条
    # （数组超了直接 400）。local 档没有这个限制，10 只是稍慢一点，不值得为它分两套默认值。
    embed_batch_size: int = Field(default=10, ge=1, le=64)
    # 请求体里是否带 `dimensions`。OpenAI 与百炼都支持，老网关可能不认，故默认不发。
    embed_send_dimensions: bool = False

    # ---- 知识库：精排 ----
    rerank_provider: Literal["local", "remote", "off"] = "off"
    rerank_model: str = "bge-reranker-v2-m3"
    rerank_device: str = "cuda"
    rerank_local_path: str | None = None
    rerank_base_url: str | None = None
    rerank_api_key: str | None = None
    # 云端档的精排模型名（本地档用 `rerank_model`），理由同 `embed_remote_model`
    rerank_remote_model: str | None = None
    rerank_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    # 送进精排的候选数。这个值直接决定延迟（2C2G 上 10 对约 2.9 秒）。
    rerank_top_n: int = Field(default=10, ge=1, le=50)

    # ---- 知识库：检索与拒答 ----
    # 召回多少块送进精排。20 是探针里的实测值：recall@20 已经 15/15，再多只是白花延迟。
    kb_recall_k: int = Field(default=20, ge=1, le=100)
    # 精排分数低于它就拒答。**0.5 是 297 块语料下扫出来的**（可答 0.876 起、不可答 0.087 止），
    # 换 provider 或语料大改之后必须重新标定，不能当常数用。
    kb_answer_min_score: float = Field(default=0.5, ge=0.0, le=1.0)
    # 最终给用户看几块
    kb_top_k: int = Field(default=5, ge=1, le=20)

    # ---- CRM：公海回收 ----
    # 闲置超过这么多天，私海客户自动回到公海（跟进 / 联系 / 建档时间取最新那个算起）
    crm_public_recycle_days: int = Field(default=30, ge=1, le=3650)
    # 后台多久扫一次；0 = 不启动后台循环（测试与 CI 用），靠手工触发接口验
    crm_recycle_interval_minutes: int = Field(default=60, ge=0, le=1440)

    # ---- 风险扫描 ----
    # 订单「已确认」超过这么多天还没出库，算停滞
    risk_order_stale_days: int = Field(default=3, ge=1, le=365)
    # 智能体定时循环多久看一眼（分钟）；0 = 不启动后台循环，只做手工执行（测试与 CI 用）
    agent_tick_minutes: int = Field(default=1, ge=0, le=1440)

    # ---- 前端开发服务器（仅 dev 的 Origin 白名单；prod 前后端同源，用不到 CORS）----
    # 5173 是 Vite 默认端口，4000 是本项目前端实际端口
    # （改端口必须同步这里，见 plan-changes D-008.4）
    dev_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4000",
            "http://127.0.0.1:4000",
        ]
    )

    # ---- 派生属性 ----
    @property
    def is_prod(self) -> bool:
        return self.app_env == "prod"

    @property
    def cookie_prefix(self) -> str:
        """prod 用 `__Host-` 前缀：强制 Secure + Path=/ + 无 Domain，浏览器层面防覆盖。"""
        return "__Host-" if self.use_host_prefix else ""

    @property
    def use_host_prefix(self) -> bool:
        """`__Host-` 前缀要求 Secure，也就是要求 HTTPS——演示机没有证书时只能放弃它。"""
        return self.is_prod and not self.insecure_http

    @property
    def access_cookie_name(self) -> str:
        return f"{self.cookie_prefix}eaw_access"

    @property
    def refresh_cookie_name(self) -> str:
        return f"{self.cookie_prefix}eaw_refresh"

    @property
    def csrf_cookie_name(self) -> str:
        return f"{self.cookie_prefix}eaw_csrf"

    @property
    def allowed_origins(self) -> list[str]:
        """同源始终允许；dev 额外允许前端 dev server。"""
        if self.is_prod:
            return []
        return self.dev_origins

    @property
    def llm_configured(self) -> bool:
        """没配端点或密钥就是"降级模式"，不是错误——演示动线照样能走完。"""
        return bool(self.llm_base_url and self.llm_api_key)

    @property
    def cookie_secure(self) -> bool:
        """prod 走 HTTPS，Cookie 必须 Secure；dev 走 http://localhost 只能是 False。"""
        return self.is_prod and not self.insecure_http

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
