# backend

FastAPI + SQLAlchemy 2.0（异步）+ PostgreSQL 16 + pgvector。Python 3.12，包管理 uv。

## 本地起服务

```powershell
# 1) 数据库
cd ..\deploy
copy .env.example .env
docker compose up -d db
docker compose ps                     # 等到 (healthy)

# 2) 后端
cd ..\backend
copy .env.example .env                # 首次
uv sync                               # 装依赖（按 uv.lock）
uv run alembic upgrade head           # 建表
uv run uvicorn app.main:app --reload --port 8000
```

打开 <http://127.0.0.1:8000/docs>。

## 常用命令

| 目的 | 命令 |
|---|---|
| 跑测试（全部） | `uv run pytest` |
| 跑测试（不连库） | `uv run pytest -m "not db"` |
| lint + 格式化 | `uv run ruff check . --fix`；`uv run ruff format .` |
| 类型检查 | `uv run mypy app` |
| 新建迁移 | `uv run alembic revision --autogenerate -m "说明"` |
| 升/降级 | `uv run alembic upgrade head` / `uv run alembic downgrade -1` |
| 迁移 SQL（不执行） | `uv run alembic upgrade head --sql` |

## 约定

- **autogenerate 结果必须人工复核**再提交（plan §8.2）。
- 模型里用 `app.core.db.relationship`（默认 `lazy="raise"`），需要关联数据显式 `selectinload`。
- 业务接口统一返回信封 `{code, message, data, trace_id}`；`/healthz`、`/readyz` 例外。
- 密码、Cookie、Token、连接串**不写进代码和日志**；日志有兜底脱敏 filter。
- 目录职责见 `docs/plan.md` §2.3：`core/` 基建，`models/` 表，`schemas/` DTO，
  `api/v1/` 路由，`services/` 业务规则，`ai/` 智能层（期二才开始写）。
