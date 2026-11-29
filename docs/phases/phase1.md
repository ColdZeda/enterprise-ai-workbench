# phase1 — 人工闭环 + 工程基线

> 对应 `docs/plan.md` §7「期一」。阶段结束封口，不再追加；新内容进 phase2。
> **本阶段不写任何 AI 代码。** `ai_action` / `ai_draft` 两张表此时就建好（空表），避免期二返工。

## 目标

把最容易拖到最后的问题在第一期证明可行：环境、迁移、权限收口、采购链的事务与幂等。
**同时把"钱和库存"的正确性测试在这一期做完——它是基线，不是后期可选项。**

## 开工动作

1. 读 `AGENTS.md` → `STATUS.md` → `docs/plan.md` §3（数据模型）、§4（状态机与事务）、§6（权限）。
2. 建 todo，向用户复述：本期范围、将要创建的目录、验收方式。
3. `git init`（若用户已确认），首个 commit 只放骨架与文档。
4. 每完成一项，把证据（命令 + 输出摘要 + 日期）追加到本文件「证据」区。

## 任务

### 工程基线
- [x] PostgreSQL 16 + pgvector（docker compose）— 2026-11-29
- [x] FastAPI 骨架 + 配置分层（dev/prod）+ `.env.example` — 2026-11-29
- [x] SQLAlchemy 2.0 异步会话（`AsyncSession`，`lazy="raise"`，`expire_on_commit=False`）
- [x] Alembic（async 模板，迁移用 `run_sync` 执行同步 API）
- [x] uv + 依赖锁定（`uv.lock`，CI `--locked`）
- [x] pytest + CI（lint / test / 迁移升降级）
- [x] 日志脱敏（密码、Cookie、Authorization、密钥、base64）
- [x] 统一响应封装 + 全局异常处理
- [x] 时区：DB 存 UTC，业务日按 `Asia/Shanghai`

### 认证与权限
- [x] PyJWT（固定 alg/iss/aud，强制 exp/iat/sub/jti）
- [x] httpOnly cookie + CSRF（token + Origin + Fetch Metadata）
- [x] 会话撤销（退出/改密/禁用）
- [x] 组织：企业、部门、员工、角色
- [x] 数据权限收口 `apply_scope()`（本人/本部门/全企业）
- [x] 菜单码 + `require_menu()` 依赖

### 采购链
- [ ] 表：`md_supplier`、`md_item`、`pr_request`、`pr_request_item`、`pr_approval`、`pr_receipt`、`pr_receipt_item`、`inv_movement`、`fin_payable`
- [ ] `ai_action`、`ai_draft` 建表（空表）
- [ ] 采购申请：多明细、`Draft→Pending→Approved/Rejected` 状态机
- [ ] 单级审批（5000 元以上标记需二级，字段预留）
- [ ] 整单收货：同事务写收货单 + 明细 + 流水 + 余额 + 应付
- [ ] 库存：`stock_num` + `before_qty/after_qty`；按固定顺序锁物料防死锁
- [ ] 单号原子发号（禁用 `COUNT(*)+1`）
- [ ] 未付款收货整单撤销（三条件判断 + 反向流水 + 应付 void）
- [ ] 种子数据

## 门槛（全部满足才算完成）

- [ ] 手动走完：建申请 → 提交 → 审批 → 收货 → 库存 +N → 生成应付
- [ ] 撤销收货：反向流水正确、收货 `reversed`、应付 `void`、PR 回 `approved`
- [ ] 并发收货只入账一次（`UNIQUE(enterprise_id, request_id)` 生效）
- [ ] 重复提交返回 409 或幂等成功，**不产生重复单据**
- [ ] 越权：低权限用户读/写他人数据被拒（有测试，不只测列表）
- [ ] 迁移：空库 `upgrade head` 与 `downgrade` 在 CI 均通过
- [ ] 备份：`pg_dump` 后能恢复到新库并跑通一次收货
- [ ] 无任何 AI 代码抢跑

## 证据

（完成后追加：命令 + 输出摘要 + 日期）

### 2026-11-29 · 工程基线

| 项 | 命令 | 结果 |
|---|---|---|
| 数据库 | `docker compose up -d db` | `eaw-db` healthy；`PostgreSQL 16.16`，`SHOW timezone` = `UTC`，`vector` 扩展 `0.8.7` 可用 |
| 依赖 | `uv sync` | Python 3.12.13；fastapi 0.165.0 / starlette 1.10.0 / pydantic 2.14.4 / SQLAlchemy 2.0.58 / alembic 1.20.1 / asyncpg 0.32.0 / PyJWT 2.15.1 |
| 迁移升 | `uv run alembic upgrade head` | `0001 (head)`；`pg_extension` 里 `vector 0.8.7` 存在 |
| 迁移降 | `uv run alembic downgrade base` | 扩展计数变 0（真正可回滚，不是空壳 `pass`） |
| 迁移再升 | `uv run alembic upgrade head` | 恢复 `vector 0.8.7` |
| lint | `uv run ruff check .` | All checks passed |
| 类型 | `uv run mypy app` | Success: no issues found in 16 source files |
| 测试 | `uv run pytest` | 22 passed |
| 冒烟 | `uvicorn app.main:app` + 请求 | `/healthz` 200 `{"status":"ok"}`；`/readyz` 200 `database:true, pgvector:true`；`/api/v1/meta` 200 信封且 `business_date` 按 `Asia/Shanghai` 换算正确（UTC 11-28 18:50 → 业务日 11-29）；未知路由 404 走信封 |

发现的三个真实缺陷（已修，记入 `docs/plan-changes.md` D-003）：

1. `alembic.ini` 被 Locale 编码（GBK）读取 → 含中文即崩。（D-003.1）
2. Windows / slim 镜像缺 IANA 时区库 → `ZoneInfo` 抛错，被自己的校验包装成"时区名不合法"，误导排查。（D-003.3）
3. 脱敏顺序错误：`Authorization: Bearer <token>` 先把 `Bearer` 当值打码，真 token 反而漏出；JSON 带引号的键（`"api_key": "..."`）完全没被识别。（由单元测试抓到）

### 2026-11-29 · 认证与权限

| 项 | 命令 / 操作 | 结果 |
|---|---|---|
| 迁移 | `uv run alembic upgrade head` | `0002` 建出 `enterprise` / `sys_dept` / `sys_role` / `sys_user` 四张表 |
| 种子 | `uv run python -m app.seed` | 1 企业 / 4 部门 / 4 角色 / 4 账号（admin、buyer01、sales01、wh01），演示口令 `Eaw@2026demo` |
| lint / 类型 | `ruff check` · `ruff format --check` · `mypy app` | 全过；mypy 37 files 无 issue |
| 测试 | `uv run pytest` | **48 passed** |
| 登录真实链路 | `uvicorn` + 真实 Cookie | `eaw_access`、`eaw_csrf` 两个 cookie；响应体里搜不到 `eyJ` 开头的令牌 |
| CSRF | 带 cookie 不带头 | `403 CSRF_REJECTED`；补上 `X-CSRF-Token` 后 `200` 建部门成功 |
| 跨站来源 | `Origin: http://evil.example` | `403 CSRF_REJECTED` |
| 菜单码 | `buyer01` 访问 `/org/users`、`/org/roles` | 均 `403 FORBIDDEN`（采购角色没有这两个码） |
| 数据范围 | `buyer01` 列表 | 只见本部门 1 行（`total=1`） |
| 跨部门详情 | `buyer01` 读他部门员工 ID | `404`（与"不存在"同码，不泄露存在性） |
| 会话撤销 | 退出后用旧令牌请求 | `401 TOKEN_INVALID`（`token_version` 已 +1） |
| 禁用生效 | 改 `status=0` 后请求 | `401`，不必等令牌过期 |
| 改密 | `change-password` | 旧口令失效、新口令可登录，旧会话立即失效 |
| 限流 | 连续 5 次错误口令 | 第 6 次 `429 RATE_LIMITED` |

门槛进度：**越权负向测试**在组织域已闭环（列表 / 详情 / 写操作三类都有用例），
采购链域的三类越权随表落地时补，因此该门槛仍留未勾。
