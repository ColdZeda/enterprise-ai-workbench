# STATUS

> 更新于 2026-11-29。滚动覆盖，不追加历史。目标：10 秒读完。

## 现在在哪

**期一进行中：工程基线已落地并自证，下一步做认证与权限。**

已开工（2026-11-29）。仓库 `repo\` 已 `git init`（`main`），远程仓库尚未创建、未 push。

工程基线已完成（`docs/phases/phase1.md` 有完整证据）：

- PostgreSQL 16.16 + pgvector 0.8.7，容器 `eaw-db`，`deploy/docker-compose.yml`
- FastAPI 0.165 + SQLAlchemy 2.0.58 异步 + Alembic 1.20（async env）+ uv 锁定
- 配置分层（dev/prod，prod 用占位密钥即拒绝启动）、统一响应信封、全局异常、trace_id、日志脱敏
- **迁移真正可回滚**：`upgrade head` → `downgrade base`（扩展真的被删）→ `upgrade head`
- ruff / mypy strict / pytest 22 passed / CI workflow 已写（lint → mypy → 迁移升降 → pytest）

未开始：

- 认证与权限（PyJWT + Cookie + CSRF + 会话撤销、组织、`apply_scope`、菜单码）
- 采购链 9 张表与三条事务
- 前端（`frontend/` 只有占位 README，等 `/api/v1/auth/*` 可用后从模板 v2.10.0 起）

## 下一步

1. **认证与权限**：PyJWT（固定 alg/iss/aud，强制 exp/iat/sub/jti）→ httpOnly cookie + CSRF → 会话撤销 → 组织/角色/菜单码 → `apply_scope()`。
2. 再进采购链：表 → 状态机 → 收货事务 → 撤销收货 → 库存流水。
3. 期一门槛里那条最容易漏的：**越权负向测试**（不只测列表，还要测详情与写操作）。

## 卡点

无技术卡点。

## 已定决策摘要（全文在 `docs/plan.md` §12，共 26 条）

| 主题 | 决定 |
|---|---|
| 后端 | Python 3.12 + FastAPI + SQLAlchemy 2.0（异步） + Alembic |
| 数据库 | **PostgreSQL 16 + pgvector，唯一存储，无 SQLite** |
| 前端 | Vue 3.5 + Vite 6 + Element Plus 2.9，起点 **vue-element-plus-admin v2.10.0（锁 commit）** |
| Node | 24 LTS，三处锁同版本 |
| 认证 | PyJWT + httpOnly cookie + CSRF + 会话撤销（**不用 python-jose**） |
| P0 范围 | **采购链**：申请 → 单级审批 → 整单收货 → 库存 → 应付；销售/生产/合伙人进期三 |
| 库存 | 存余额 `stock_num` + 流水留 `before/after`，每日校验只告警不自动修 |
| 纠错 | 未付款整单撤销（反向流水 + 应付 void）；部分付款后不自动撤销 |
| AI 工具 | 期二 5–6 个，**无 write / 无 delete / 无 approve**，策略由服务端 registry 决定 |
| 草稿 | 客户端只提交 `draft_id + version + idempotency_key`；冲突 409 |
| DAG | **不做** |
| 三单匹配 | **移出 MVP**，改「申请—收货—应付核对」 |
| 工时 | 565 / 700 / 900 三档（乐观值不得低于各期下限之和 565h） |
| 远程仓库 | **GitHub 为主 + Gitee 国内镜像**；开工时 `git init`（已执行） |

## 环境事实（本机现状）

| 项 | 值 |
|---|---|
| DB 容器 | `eaw-db`（`pgvector/pgvector:pg16`），映射 5432，卷 `eaw-pgdata` |
| API 端口 | 8000 |
| Python | uv 托管的 3.12.13（系统 PATH 上的 `python` 是 3.13.9，**不要用它跑本项目**） |
| 依赖安装 | `uv sync`；`UV_DEFAULT_INDEX` 用过 `pypi.tuna.tsinghua.edu.cn` |
| Docker 镜像源 | Docker Hub 直连失败（`unexpected media type text/html`），走 `docker.m.daocloud.io` 拉后 `docker tag` |
| 已知坑 | 配置文件（`alembic.ini` / `.env`）必须纯 ASCII，见 `plan-changes.md` D-003.1 |
