# phase1 — 人工闭环 + 工程基线

> **已封口 2026-11-29。** 本文件不再追加；期一之后的新内容进 `phase2.md`。
> 对应 `docs/plan.md` §7「期一」。三个任务组与八条门槛全部勾完。
> **本阶段不写任何 AI 代码。** `ai_action` / `ai_draft` 两张表此时就建好（空表），避免期二返工。

## 封口小结

| 项 | 数量 |
|---|---|
| 提交 | 6 个（`d3fccfb` … `50c0330`） |
| 数据表 | 17 张（`0003` 迁移后） |
| 接口 | 认证 6 · 组织 14 · 主数据 6 · 采购 12 · 库存 2 · 财务 1 |
| 测试 | 65 个，全绿；ruff + mypy strict 干净 |
| 基线改动 | 1 处（`pr_receipt` 改部分唯一索引），`plan.md` v1.0 → v1.1 |
| 遗留 | 备份演练已做；远程仓库与 CI 实跑未开始；前端未起步（属期二） |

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
- [x] 表：`md_supplier`、`md_item`、`pr_request`、`pr_request_item`、`pr_approval`、`pr_receipt`、`pr_receipt_item`、`inv_movement`、`fin_payable`
- [x] `ai_action`、`ai_draft` 建表（空表）
- [x] 采购申请：多明细、`Draft→Pending→Approved/Rejected` 状态机
- [x] 单级审批（5000 元以上标记需二级，字段预留）
- [x] 整单收货：同事务写收货单 + 明细 + 流水 + 余额 + 应付
- [x] 库存：`stock_num` + `before_qty/after_qty`；按固定顺序锁物料防死锁
- [x] 单号原子发号（禁用 `COUNT(*)+1`）
- [x] 未付款收货整单撤销（三条件判断 + 反向流水 + 应付 void）
- [x] 种子数据

## 门槛（全部满足才算完成）

- [x] 手动走完：建申请 → 提交 → 审批 → 收货 → 库存 +N → 生成应付
- [x] 撤销收货：反向流水正确、收货 `reversed`、应付 `void`、PR 回 `approved`
- [x] 并发收货只入账一次（`UNIQUE(enterprise_id, request_id)` 生效）
- [x] 重复提交返回 409 或幂等成功，**不产生重复单据**
- [x] 越权：低权限用户读/写他人数据被拒（有测试，不只测列表）
- [x] 迁移：空库 `upgrade head` 与 `downgrade` 通过（**本地已验，CI job 已写但尚未在 GitHub 跑过**——远程仓库还没建）
- [x] 备份：`pg_dump` 后能恢复到新库并跑通一次收货
- [x] 无任何 AI 代码抢跑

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
| 种子 | `uv run python -m app.seed` | 1 企业 / 4 部门 / 4 角色 / 4 账号（admin、buyer01、sales01、wh01），演示口令 `testtest`（2026-12-17 从 `Eaw@2026demo` 改，见 D-040） |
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

门槛进度：**越权负向测试**在组织域与采购链域都已闭环（列表 / 详情 / 写操作三类都有用例）。

### 2026-11-29 · 采购链

| 项 | 命令 / 操作 | 结果 |
|---|---|---|
| 迁移 | `uv run alembic upgrade head` | `0003` 建出 12 张表（含 `ai_action`/`ai_draft` 空表），另建 3 个单号序列 |
| 迁移回滚 | `alembic downgrade 0002` → `upgrade head` | 12 张表与 3 个序列都被删干净再重建，表数回到 17 |
| 种子 | `uv run python -m app.seed` | 3 供应商 / 8 物料（**2 个低于安全线**）/ 2 张历史采购单 / **5 条流水** / 2 张应付（1 张逾期） |
| 测试 | `uv run pytest` | **65 passed**（新增 `test_purchase_chain.py` 17 条） |
| lint / 类型 | `ruff check` · `ruff format --check` · `mypy app` | 全过，mypy 50 files strict 无 issue |
| 真实链路 | `uvicorn` + HTTP | 建单 `PR-…-0003`（总额 2055.00，两行明细）→ 提交 → 审批 → 收货 `RC-…-0003` → IT-002 库存 90→95 → 撤销 → 95→90，应付 `void`，`low-stock` 仍返回 2 条 |
| 应付 | 超管查 `/fin/payables` | 3 张：2 张 `unpaid`（其中 1 张 `due=2026-11-24` 已逾期）、1 张 `void`；到期日 = 业务日 + 供应商账期（30 天 → `2026-12-29`） |
| 权限分档 | `buyer01` 查 `/fin/payables` | `403 缺少功能权限：fin:payable`（采购看不到应付，符合角色预设） |

关键用例（都走真实 HTTP，不绕服务层）：

- **并发收货只入账一次**：两个会话同时 POST `/receive`，结果必然是 `[200, 409]`，库存只加一次、应付只多一张
- **撤销三条件**：部分付款（`paid_amount=1.00`）→ 409；`status=unpaid` 且 `paid_amount=0` 但存在有效 `fin_payment` → 409；库存不足以冲销 → 409
- **版本冲突**：用过期 `version` 审批 → 409
- **越权**：仓管（dept 4）看不到采购部（dept 2）的申请，详情 404；销售无采购菜单 → 403

施工中发现并修正的基线矛盾（记入 `plan-changes.md` D-005）：

1. `pr_receipt` 原定 `UNIQUE(enterprise_id, request_id)` 与「撤销后重新收货」直接冲突 → 改**部分唯一索引** `WHERE status='posted'`（plan.md 升 v1.1）。
2. 撤销收货的数据范围最初按 `received_by` 判，测出"部门采购员撤销本部门单据被误拒" → 改按**来源申请所属部门**判。
3. `TRUNCATE enterprise CASCADE` 清不干净业务表（`enterprise_id` 无外键）→ 测试夹具改显式列 16 张表。

### 2026-11-29 · 备份与恢复演练

```
docker exec eaw-db sh -c "pg_dump -U eaw -d eaw -Fc -f /tmp/eaw.dump"     # 71K
docker exec eaw-db psql -U eaw -d postgres -c "CREATE DATABASE eaw_restore OWNER eaw;"
docker exec eaw-db sh -c "pg_restore -U eaw -d eaw_restore /tmp/eaw.dump"  # RESTORE_OK
```

恢复后核对：`pr_request=3` / `inv_movement=9` / `fin_payable=3` / `sys_user=4` / `alembic_version=0003`，
与原库一致。

然后把 `EAW_DATABASE_URL` 指向 `eaw_restore` 跑整套采购链测试：**17 passed**。
即"恢复出来的库不仅结构对，业务链能真跑通"，不是只看表存在。

演练后已 `DROP DATABASE eaw_restore`。
