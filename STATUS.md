# STATUS

> 更新于 2026-11-30。滚动覆盖，不追加历史。目标：10 秒读完。

## 接手清单（上下文压缩后从这里开始）

1. 读 `AGENTS.md`（红线 + §5 环境陷阱 + **§6 我自己反复犯的错**）→ 本文件 → `docs/plan.md` §1/§12 → `docs/phases/phase3.md`
2. **期二封口，期三的「3-前置」也全部完成**（人工业务链界面：建单→提交→审批→收货→库存→应付→付款）。
   下一步是 plan §7 的 **3A-1 知识库**：先把技术方案定下来（切片粒度 / 向量模型走远程还是本地 / 拒答阈值），再动手写
3. 动手前先跑一遍确认环境没坏：
   ```powershell
   cd repo\deploy; docker compose up -d db        # Docker Desktop 要先启动
   cd ..\backend; uv run pytest -m "not db"       # 不连库的快速自检
   uv run pytest                                  # 全量 102 passed，约 100 秒
   ```
4. 起两个服务（开发时要两个终端）：
   ```powershell
   cd repo\backend;  uv run uvicorn app.main:app --port 8000
   cd repo\frontend; pnpm install; pnpm dev       # http://127.0.0.1:4000，/api 代理到 8000
   ```
   提交前必过四道：`pnpm ts:check` · `pnpm build` · `uv run ruff check` · `uv run mypy app`
5. 推代码记得**两个远端都推**（`origin` + `gitee`），见 AGENTS §4

## 现在在哪

**期一 封口 · 期二 封口 · 期三的「3-前置」完成。** 现在停在期三 3A 的门口。

- `docs/phases/phase1.md`：任务与门槛全勾（含备份恢复演练），已封口
- `docs/phases/phase2.md`：同上，含前端五件与无 key 降级演示
- `docs/phases/phase3.md`：**进行中**，3-前置 四段全勾，3A-1 / 3A-2 / 3B / 3C 未开始

**两个远端都在**：<https://github.com/ColdZeda/enterprise-ai-workbench>（`origin`，主）
+ <https://gitee.com/ColdZeda/enterprise-ai-workbench>（`gitee`，镜像）。tag `phase2` 已推。
**CI 到 #12，最新一次双 job 全绿**：backend（ruff / mypy / 迁移升降 / **102 测试**）
+ frontend（pnpm 锁定安装 / vue-tsc / 生产构建）。

已完成：

- **工程基线**：PG 16.16 + pgvector 0.8.7（`eaw-db`）；FastAPI 0.165 + SQLAlchemy 2.0.58 异步
  + Alembic 1.20；配置分层、信封、全局异常、trace_id、日志脱敏；迁移升降真回滚；
  ruff / mypy strict / pytest / CI 双 job
- **认证与权限**：PyJWT（单算法 + 6 claim 强制）+ httpOnly cookie + CSRF 三道 + `token_version`
  会话撤销 + 登录限流；组织四表；菜单码 `require_menu()`；数据范围 `apply_scope()` / `ensure_visible()`
- **采购链（后端 + 界面）**：12 张表；申请→审批→整单收货→库存→应付→付款；撤销收货三条件；
  付款幂等（唯一约束兜底 + 超额拒绝 + 行锁串行化）
- **AI 层**：网关（4 条降级路径）+ 6 个工具（4 read + 2 draft，无 write）+ `ai_action` 台账
  + 规则引擎 + 草稿（payload/snapshot/version/diff/basis/stale）+ 确认协议（幂等/409/重验权限）
- **前端 9 个页面**：登录 / 待办工作台 / 待审草稿箱 / AI 动作台账 / 助手浮层 /
  采购申请 / 审批 / 收货 / 库存 / 应付（含付款）
- **17 张表、102 个测试全绿**，ruff / mypy strict（67 文件）干净；前端 `ts:check` 与 `build` 通过

真机验证过的两条主线（截图在 `docs/evidence/`）：

1. **AI 线**：无 key 问答 → 建议卡 → 表单 → 草稿（2150.00）→ 确认 → 采购申请
2. **人工线**：建单 PR-20261129-0004（35.00）→ 提交 → 审批 → 整单收货 RC-…-0003 →
   IT-001 库存 600→700 → 应付 35.00 → 付款 800 + 1087 → 付清

低权限也验过：`sales01` 只有 `workbench:todo`，菜单收敛到 1 项、建单/审批/付款按钮全部不出现。

未做（登记在 `docs/candidates.md`，不是承诺）：

- 组织管理页面（部门/角色/员工），后端接口早已就绪
- 3A–3C 全部内容（知识库 / CRM / 销售订单 / 工单 / 合伙人 / 站内消息）
- 期四部署（阿里云 2C2G，与 commerce-core / grounded-qa 三选一）

## 下一步

**期三 3-前置 已全部完成**：建单 → 提交 → 审批 → 收货 → 库存 → 应付 → 付款，整条人在界面上点点点就能走完。
清单在 `docs/phases/phase3.md`。

接下来按 plan §7 走，顺序：

1. **3A-1 知识库**：文档上传/切片/权限/版本恢复/问答/拒答（出口：能问答且能拒答，引用可展开）
2. 3A-2 CRM（客户/公海/跟进/日报，出口：公海回收定时任务跑通）
3. 3B 销售订单 + 出库 + 经营日报（应付付款页已在 3-前置 做完）
4. 3C 工单 + 合伙人 + 风险扫描 + 智能体任务 + 站内消息
5. 期四：阿里云 2C2G 部署（与 commerce-core / grounded-qa 三选一，先量内存）

## 已完成（期二 · 前端）

| 组件 | 位置 | 要点 |
|---|---|---|
| 模板基线 | `frontend/` | v2.10.0 锁 commit；删 mock 与演示页；保留布局/标签页/i18n/主题 |
| 请求层 | `src/axios/` | cookie 鉴权（无 Authorization 头）+ CSRF 双重提交 + 信封 `code:"OK"` |
| 菜单 → 路由 | `src/utils/menuRoute.ts` | `meta.menu` 菜单码过滤；前端不认角色名 |
| 登录 | `src/views/Login/Login.vue` | 只记账号不记口令；登录后按 `menu_codes` 建路由 |
| 工作台 | `src/views/Workbench/Index.vue` | 四个统计卡按权限逐个请求；最近 AI 动作 |
| 草稿箱 | `src/views/Ai/Drafts.vue` | 依据 + 字段级 diff + 幂等确认 + 驳回；错误分支可读 |
| 台账页 | `src/views/Ai/Actions.vue` | 展开看 args/result；降级原因单独标注 |
| 助手浮层 | `src/components/Assistant/index.vue` | 挂在 Layout 上；degraded 时切建议卡 + 表单 |

## 已完成（期二 · 后端）

| 组件 | 位置 | 要点 |
|---|---|---|
| 网关 | `app/ai/gateway.py` | 单一出口；四种降级；签名里没有 session |
| 场景 | `app/ai/scenes.py` | 4 场景枚举，未知值 422 |
| 策略 | `app/ai/policy.py` | `write` 在注册时抛异常 |
| 工具 | `app/ai/tools/` | 6 个：4 × read + 2 × draft，可用性 = 场景 ∩ 菜单码 |
| 规则 | `app/ai/rules.py` | 确定性意图；没说是哪个物料就不猜 |
| 台账 | `app/ai/ledger.py` | `ai_action` 唯一写入点；`jsonable()` 洗 JSONB |
| 草稿 | `app/services/draft.py` | payload + snapshot + version；diff / basis / stale |
| 编排 | `app/services/assistant.py` | 取数 → 结束事务 → 调模型 → 新事务落账 |
| 接口 | `/assistant/{ask,actions,scenes,drafts}` | 期二结束时 93 个测试 |

## 已完成（期三 · 3-前置）

| 组件 | 位置 | 要点 |
|---|---|---|
| 采购申请 | `src/views/Purchase/Requests.vue` | 列表 + 新建表单 + 详情抽屉 |
| 审批 | `src/views/Purchase/Approve.vue` | 默认只列待审批；通过/驳回带意见 |
| 收货 | `src/views/Inventory/Receipts.vue` | 待收货（已通过未收满）+ 收货单 + 撤销 |
| 库存 | `src/views/Inventory/Stock.vue` | 物料 + 低于安全线 + 点开看流水 |
| 应付 | `src/views/Finance/Payables.vue` | 状态筛选 + 未结清/逾期汇总 + 逾期高亮 + **付款/记录** |
| 付款 | `app/services/finance.py` + `POST /fin/payables/{id}/payments` | 锁行 + 幂等键 + 超额拒绝；同事务回写应付 |
| 共用 | `src/views/Purchase/components/` | `RequestsList` / `RequestDetail` / `CreateDialog` |
| 接口 | `src/api/{purchase,masterdata,inventory,finance}` | 前两段只调已有接口；**付款这一段新增了后端接口**（D-010） |

真机验证三条链：
- 采购：建单 PR-20261129-0004（35.00）→ 提交（v0→v1）→ 审批通过（v1→v2），意见原文落 `pr_approval`
- 收货：整单收货生成 RC-20261129-0003 → IT-001 库存 600→700（流水两条可追溯）→ 自动生成应付 35.00
- 付款：应付 #2 付 800 → `partially_paid`；再付 1087 → `paid`；同 key 连发三次只入账一次

截图在 `docs/evidence/phase3/`（`approve-flow.png` / `receipts.png` / `stock-flow.png` / `payables.png` / `payment-dialog.png`）。

## 卡点

无。远程仓库（GitHub + Gitee 镜像）、CI 双 job、备份演练都已闭环。

## 已定决策摘要（全文在 `docs/plan.md` §12，共 26 条）

| 主题 | 决定 |
|---|---|
| 后端 | Python 3.12 + FastAPI + SQLAlchemy 2.0（异步） + Alembic |
| 数据库 | **PostgreSQL 16 + pgvector，唯一存储，无 SQLite** |
| 前端 | Vue 3.5 + Vite 6 + Element Plus 2.9，起点 **vue-element-plus-admin v2.10.0（锁 commit）** |
| 认证 | PyJWT + httpOnly cookie + CSRF + 会话撤销；撤销粒度 = **该用户全部设备**（单设备要新表，未做） |
| P0 范围 | **采购链**：申请 → 单级审批 → 整单收货 → 库存 → 应付 → 付款（幂等） |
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
| 测试 | `uv run pytest`（**102 条**，约 100 秒）；`uv run pytest -m "not db"` 不连库、秒级 |
| 提交 | `main` 与 origin（GitHub）+ gitee（镜像）三方同步；tag `phase2` 已推 |
| 已知坑 | `AGENTS.md` §5（环境 12 条）+ **§6（我自己反复犯的 8 条）**，都踩过 |
