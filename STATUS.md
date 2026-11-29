# STATUS

> 更新于 2026-11-29。滚动覆盖，不追加历史。目标：10 秒读完。

## 现在在哪

**期一已封口（2026-11-29）。期二进行中：AI 网关、只读工具、台账、问答接口已完成。**

`docs/phases/phase1.md` 的任务与门槛**全部勾掉**（含备份恢复演练），文件已标记封口，不再追加；
新内容进 `phase2.md`。

**远程仓库已建立并推送**：<https://github.com/ColdZeda/enterprise-ai-workbench>（public）。
**CI 首次实跑 success**（run #1）：ruff → format → mypy → 迁移升/降/升 → 65 个测试，
全程跑在 `pgvector/pgvector:pg16` service 容器上。

已完成：

- **工程基线**：PG 16.16 + pgvector 0.8.7（`eaw-db`）；FastAPI 0.165 + SQLAlchemy 2.0.58 异步
  + Alembic 1.20；配置分层、信封、全局异常、trace_id、日志脱敏；迁移升降真回滚；
  ruff / mypy strict / pytest / CI workflow
- **认证与权限**：PyJWT（单算法 + 6 claim 强制）+ httpOnly cookie + CSRF 三道 + `token_version`
  会话撤销 + 登录限流；组织四表；菜单码 `require_menu()`；数据范围 `apply_scope()` / `ensure_visible()`
- **采购链**：12 张表（含 `ai_action` / `ai_draft` 空表）；申请→审批→整单收货→库存→应付；
  撤销收货三条件；`fin_payment` 空表提前建（撤销判定要用）
- **17 张表、65 个测试全绿**，ruff / mypy strict 干净

未做：

- **前端一行没有**（`frontend/` 只有占位 README）。UI 从期二的「待审草稿箱 + AI 动作详情 + 浮层」起
- 期二剩余：`draft_purchase_request` / `revise_draft` 两个 draft 档工具、草稿确认协议
  （version / expires / snapshot / 409）、前端三个界面

## 下一步

期二后半段，顺序：

1. **draft 档工具**：`draft_purchase_request` / `revise_draft`，只写 `ai_draft`，不碰业务表
2. **草稿确认协议**：客户端只提交 `draft_id + version + idempotency_key`；`source_snapshot` 比对，
   依据变了标 `stale`；确认时重验用户状态/权限/数据范围；生成的 PR 带唯一 `source_draft_id`
3. **前端起步**：vue-element-plus-admin v2.10.0（锁 commit）→ 登录页 → 待审草稿箱 + 动作详情 + diff

期二结束即形成「求职展示版」。

## 已完成（期二 · 网关与只读问答）

| 组件 | 位置 | 要点 |
|---|---|---|
| 网关 | `app/ai/gateway.py` | 单一出口；无端点/超时/HTTP 错误/返回体不合法四种降级；**签名里没有 session**，物理上不可能在事务内调 |
| 场景 | `app/ai/scenes.py` | 4 个场景枚举，未知值 422；场景 → 允许工具的表 |
| 策略 | `app/ai/policy.py` | `read`/`draft` 可用，`write` 在**注册时**就抛异常 |
| 工具 | `app/ai/tools/` | 4 个只读工具（库存/供应商/历史价/在途），可用性 = 场景 ∩ 菜单码 |
| 规则 | `app/ai/rules.py` | 确定性意图识别；**没说是哪个物料就不猜**；降级必须显式标注 |
| 台账 | `app/ai/ledger.py` | `ai_action` 唯一写入点；非超管只看自己的动作 |
| 编排 | `app/services/assistant.py` | 取数 → 结束事务 → 调模型 → 新事务落账 |
| 接口 | `/assistant/ask`·`actions`·`scenes` | 79 个测试覆盖（全量 79 passed） |

## 卡点

无。远程仓库、CI、备份演练都已闭环。

## 已定决策摘要（全文在 `docs/plan.md` §12，共 26 条）

| 主题 | 决定 |
|---|---|
| 后端 | Python 3.12 + FastAPI + SQLAlchemy 2.0（异步） + Alembic |
| 数据库 | **PostgreSQL 16 + pgvector，唯一存储，无 SQLite** |
| 前端 | Vue 3.5 + Vite 6 + Element Plus 2.9，起点 **vue-element-plus-admin v2.10.0（锁 commit）** |
| 认证 | PyJWT + httpOnly cookie + CSRF + 会话撤销；撤销粒度 = **该用户全部设备**（单设备要新表，未做） |
| P0 范围 | **采购链**：申请 → 单级审批 → 整单收货 → 库存 → 应付 |
| 库存 | `stock_num` 余额 + 流水 `before/after`，`qty` 恒正、方向由 `type` 定 |
| 纠错 | 未付款整单撤销（三条件 + 反向流水 + 应付 void）；已付款走贷记 |
| 收货唯一性 | **部分唯一索引** `WHERE status='posted'`（v1.1 修正，见 D-005.1） |
| 单号 | PG 序列 `nextval()`，全局递增**不按天重置**（D-005.2） |
| AI 工具 | 期二 5–6 个，**无 write / 无 delete / 无 approve**，策略由服务端 registry 定 |
| DAG / 三单匹配 | 都不做 |
| 工时 | 565 / 700 / 900 三档 |

## 环境事实（本机现状）

| 项 | 值 |
|---|---|
| DB 容器 | `eaw-db`（`pgvector/pgvector:pg16`），5432，卷 `eaw-pgdata`；Docker Desktop 需手动启动 |
| API 端口 | 8000 |
| 演示账号 | `admin` / `buyer01` / `sales01` / `wh01`，口令 `Eaw@2026demo` |
| 种子数据 | 4 部门 / 4 角色 / 4 账号 / 3 供应商 / 8 物料（2 低库存）/ 2 历史单 / 5 流水 / 2 应付（1 逾期） |
| Python | uv 托管 3.12.13（PATH 上的 `python` 是 3.13.9，**别用它**） |
| 测试 | `uv run pytest`（65 条）；`uv run pytest -m "not db"` 不连库 |
| 已知坑 | ①配置文件必须纯 ASCII（D-003.1）②**不要用 shell 改源码**（D-004.11）③`TRUNCATE` 要显式列表（D-005.6） |
