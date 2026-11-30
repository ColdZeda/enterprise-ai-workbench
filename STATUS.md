# STATUS

> 更新于 2026-11-30。滚动覆盖，不追加历史。目标：10 秒读完。

## 接手清单（上下文压缩后从这里开始）

1. 读 `AGENTS.md`（红线 + §5 环境陷阱 + **§6 我自己反复犯的错**）→ 本文件 → `docs/plan.md` §1/§12 → `docs/phases/phase3.md`
2. **期二封口，期三「3-前置」完成，3A-1 知识库已验收**（代码在 `app/kb/` + `app/api/v1/kb.py`
   + `frontend/src/views/Kb/`，验收证据在 `docs/phases/phase3.md` 第四段）。接下来是 **3A-2 CRM**。
   RAG 的取舍、实测数据和对外口径都在 `docs/candidates.md` 的「3A-1 知识库：RAG 取舍与口径」，
   **改检索前先读那一节**——拒答阈值 0.5 的依据和"为什么 prod 不跑精排"都在里面
3. 动手前先跑一遍确认环境没坏：
   ```powershell
   cd repo\deploy; docker compose up -d db        # Docker Desktop 要先启动
   cd ..\backend; uv run pytest -m "not db"       # 不连库的快速自检
   uv run pytest                                  # 全量 208 passed，约 176 秒
   ```
   ⚠️ 跑完测试要重灌（测试与 dev 同库，夹具会 TRUNCATE）。`app.seed` **不是**重置脚本，用这两条：
   `uv run python scripts/reset_demo.py --yes`（清 23 张表 + 4 序列 + 灌种子）
   + `uv run python scripts/kb_reseed.py`（知识库 6 篇，**要后端在跑**）
4. 起两个服务（开发时要两个终端）：
   ```powershell
   cd repo\backend;  uv run uvicorn app.main:app --port 8000
   cd repo\frontend; pnpm install; pnpm dev       # http://127.0.0.1:4000，/api 代理到 8000
   ```
   提交前必过**六道，且命令要与 CI 一字不差**（见 AGENTS §5 #15）：
   `uv run ruff check .` · `uv run ruff format --check .` · `uv run mypy app` ·
   `uv run pytest` · `pnpm ts:check` · `pnpm build`
5. 推代码记得**两个远端都推**（`origin` + `gitee`），见 AGENTS §4

## 现在在哪

**期一 封口 · 期二 封口 · 期三「3-前置」完成 · 3A-1 知识库 · 3A-2 CRM · 3B 销售订单与出库 —— 均已完成。**

- `docs/phases/phase1.md`：任务与门槛全勾（含备份恢复演练），已封口
- `docs/phases/phase2.md`：同上，含前端五件与无 key 降级演示
- `docs/phases/phase3.md`：**进行中**，3-前置四段 + **3A-1（第四段）、3A-2（第五段）、3B（第六段）** 全勾；
  **只剩 3C**（生产工单 / 合伙人 / 风险扫描 / 智能体任务 / 站内消息）

**两个远端都在**：<https://github.com/ColdZeda/enterprise-ai-workbench>（`origin`，主）
+ <https://gitee.com/ColdZeda/enterprise-ai-workbench>（`gitee`，镜像）。tag `phase2` 已推。
**CI 在 `731f619` 双 job 全绿**（[run 46460883238](https://github.com/ColdZeda/enterprise-ai-workbench/actions/runs/46460883238)）：
backend 12 步全过（`ruff check .` / `ruff format --check .` / mypy / 迁移 up-down-up / **208 测试**）
+ frontend 7 步全过（锁定安装 / vue-tsc / 生产构建）。
⚠️ 此前 **`37e0b74`–`3ff26d3` 连续 10 次是红的**，红在 `backend: ruff lint`：CI 查整个 `backend/`
（含 `scripts/`），我本地只查 `app tests`，`scripts/probe_kb_*.py` 里 4 个问题一直没暴露。
根因与门禁命令已记 `AGENTS.md` §5 #15 与 §6 #9——**以后门禁命令照抄 `ci.yml`，不自己缩范围**。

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
- **24 张表、208 个测试全绿**，ruff / mypy strict（88 文件）干净；前端 `ts:check` 与 `build` 通过

真机验证过的两条主线（截图在 `docs/evidence/`）：

1. **AI 线**：无 key 问答 → 建议卡 → 表单 → 草稿（2150.00）→ 确认 → 采购申请
2. **人工线**：建单 PR-20261129-0004（35.00）→ 提交 → 审批 → 整单收货 RC-…-0003 →
   IT-001 库存 600→700 → 应付 35.00 → 付款 800 + 1087 → 付清

低权限也验过：`sales01` 只有 `workbench:todo`，菜单收敛到 1 项、建单/审批/付款按钮全部不出现。

未做（登记在 `docs/candidates.md`，不是承诺）：

- 组织管理页面（部门/角色/员工），后端接口早已就绪
- 3A–3C 全部内容（知识库 / CRM / 销售订单 / 工单 / 合伙人 / 站内消息）
- 期四（**部署已降为可选**，见 `plan-changes.md` D-012：只做本地三容器 + 服务器 `remote` 档实测）

## 下一步

**3A-1 已验收。现在先做 provider 收口，再做 3A-2 CRM。** 收口的理由见 `D-012.5` / `D-012.6`：
`off` 档会撤掉拒答护栏、换 provider 后旧向量静默失效、搜索层只有 `local + local` 一条用例。

顺序按依赖排：

1. ~~表 + 迁移~~ ✅ `kb_document` + `kb_chunk` + HNSW（0004，升降都验过）
2. ~~解析与入库~~ ✅ md/txt/docx/pdf，PDF 记页码，docx 保标题层级
3. ~~检索服务~~ ✅ 向量召回 20 → 精排 → 阈值 0.5 判拒答 → 引用带 `section_path`
4. ~~HTTP 接口~~ ✅ `/kb/documents`（上传 / 列表 / 详情 / 重灌）、`/kb/ask`；菜单码已进种子
5. ~~前端两页~~ ✅ 文档管理（上传 + 切片抽屉 + 重灌）+ 问答页（引用可展开）；**已在真实浏览器点过**
6. ~~版本恢复~~ ✅ 同名重传 → 版本 +1、旧版 `is_current=false` 且只读；内容没变不造版本；可一键回滚；**旧版本不参与问答**
7. ~~3A-1 验收~~ ✅ `phase3.md` 已勾选并封口
8. ~~provider 收口~~ ✅（2026-11-30）`off` / 精排失败改 fail-closed（`rerank_unavailable` / `no_reranker`）；
   `kb_chunk.embedding_model` 存成 `local:bge-m3` 指纹，不匹配报 `provider_mismatch` 而不是"没有相关内容"；
   补 9 格矩阵 + 3 条降级用例，测试 168 → **180**
9. ~~3A-2 CRM~~ ✅（2026-11-30）22 张表；公海认领先到先得、回收任务带 advisory lock、销售角色有 4 个 `crm:*` 码
10. ~~3B 销售订单与出库~~ ✅（2026-11-30）24 张表；出库整单扣库存（行锁 + 流水唯一约束兜重复）；
    仓库跨部门出库、销售只看自己的单；经营日报是聚合查询不建表
11. 剩下：**3C**（生产工单 + 合伙人 5 tab + 风险扫描 + 智能体任务 + 站内消息）
    → 期四（本地三容器 + 2C2G `remote` 实测）→ 期五（展示包）

> 注意：`uv run pytest` 会 TRUNCATE 业务表（测试与 dev 同库），跑完要重灌：
> `uv run python scripts/reset_demo.py --yes`（清表 + 灌种子）+ `uv run python scripts/kb_reseed.py`（知识库 6 篇）。
> **`app.seed` 不是重置脚本**，残留单据/库存它修不掉（见 AGENTS §5 #13 / `plan-changes.md` D-015）。
> **改了 `app/` 下的代码要重启后端**（dev 的 uvicorn 没开 `--reload`），否则跑的还是旧逻辑（见 AGENTS §5 #14）。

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

## 已完成（期三 · 3A-1 知识库）

| 组件 | 位置 | 要点 |
|---|---|---|
| provider 层 | `backend/app/kb/{embedding,rerank}.py` | 向量与精排各三档 `local / remote / off`；local 懒加载 + `asyncio.to_thread`；remote 走 OpenAI 兼容 `/embeddings` 与百炼 rerank |
| 错误分层 | `backend/app/kb/errors.py` | provider 失败**显式抛异常**（与网关的"永不抛"相反），降级决定留给检索层 |
| 切片器 | `backend/app/kb/chunking.py` | 标题层级为边界 + 段落优先装块 + 超长按句切 + overlap 60 + **代码块整体保留**；输出带 `section_path` |
| 配置 | `app/core/config.py` | `EAW_EMBED_*` / `EAW_RERANK_*`；`embed_dim` 默认 **1024**（表结构级约束） |
| 探针 | `backend/scripts/probe_kb_retrieval.py` | 297 块 / 20 题：`recall@5` **15/15**，可答分数 0.876–0.999 vs 不可答 **≤0.087** |
| 语料 | `seed/kb/` | 6 篇种子制度 / 流程 / 手册，约 7 500 字，切 42 块，逐条对齐代码行为 |
| 建表 | `backend/alembic/versions/0004_kb_tables.py` | `kb_document` + `kb_chunk`（`vector(1024)`）+ HNSW；upgrade / downgrade / 再 upgrade 三遍都过 |
| 解析 | `backend/app/kb/parsing.py` | md/txt（含 GBK 回退）、docx（Heading → markdown）、pdf（逐页 + 页码，不做 OCR） |
| 入库 | `backend/app/services/kb.py` | **两段式**：事务 A 落文档与切片 → **关事务**调模型 → 事务 B 回写向量；失败记 `vector_status=2` 不抛 |
| 检索与拒答 | `backend/app/kb/search.py` | 召回 20 → 精排 → **阈值 0.5 判拒**；无 provider 退字符二元组关键词检索；文档可见范围 all / dept |
| 测试 | `tests/test_kb_*.py` | **新增 56 个用例**（provider 20 / 切片 11 / 解析 10 / 入库 5 / 存储 4 / 检索 6），一律不需要真模型 |
| 接口 | `backend/app/api/v1/kb.py` | 上传（限 10 MB）/ 列表 / 详情（带切片）/ 单文档重灌 / 问答；`kb:doc` `kb:ask` 两个菜单码 |
| 前端 | `frontend/src/views/Kb/` | 文档管理（上传 + 切片抽屉 + 重灌向量）、问答页（拒答提示 + 命中可展开） |
| 真机证据 | `docs/evidence/phase3/kb-{documents,ask,versions}.png` | 浏览器点过：6 篇语料入库、切片抽屉、问答带引用、历史版本回滚；截图暴露的 5 个显示问题已修 |
| 版本恢复 | `app/services/kb.py` / `POST /kb/documents/{id}/restore` | 同名重传按内容哈希判重（没变不造版本）；旧版只读可回滚；**检索只认 `is_current`** |

## 已完成（期三 · 3A-2 CRM）

| 组件 | 位置 | 要点 |
|---|---|---|
| 建表 | `backend/alembic/versions/0005_crm_tables.py` | `crm_customer` / `crm_follow` / `crm_daily_report`；up / down / 再 up 三遍都过；**19 → 22 张表** |
| 表约束 | `app/models/crm.py` | `CHECK (is_public OR owner_user_id IS NOT NULL)`：公海无归属、私海必有归属；日报 `UNIQUE(企业, 用户, 日期)` |
| 砍掉的字段 | 同上（注释里写明） | **不做** `intention_score` / `ai_analysis` / `ai_suggest` / `ai_auto_content`——模型输出不许直写业务表（D-013.1） |
| 公海 | `app/services/crm.py` | 认领 = 单条 `UPDATE ... WHERE is_public RETURNING id`，先到先得，没抢到返回 `skipped`；释放只能放自己的 |
| 回收任务 | `app/jobs/crm_recycle.py` | `asyncio` 循环 + `pg_try_advisory_lock(8301)`；闲置天数与间隔都可配；**另有手工触发口**方便验收 |
| 跟进 | 同上 | 写 `crm_follow` 并回写 `last_follow_time` / `contact_time` / `next_follow_time`，公海客户拒绝跟进 |
| 日报 | 同上 | 一天一条覆盖写，只能写自己的 |
| 接口 | `backend/app/api/v1/crm.py` | 12 个（客户列表/新建/改/详情/释放/认领/跟进/跟进列表/日报读/日报写/手工回收/统计） |
| 权限 | `app/core/menus.py` + 种子 | 新增 `crm:customer` / `crm:public` / `crm:follow` / `crm:daily`；销售角色 = 待办 + 这 4 个 |
| 前端 | `frontend/src/views/Crm/` | 客户列表（详情抽屉 + 跟进 + 释放）、客户公海（认领 + 手工回收）、销售日报 |
| 测试 | `tests/test_crm.py` | **16 个用例**：先到先得、只能放自己的、回收只动闲置的、锁互斥、跟进回写、日报覆盖、403 |
| 真机证据 | `docs/evidence/phase3/crm-*.png` | 认领、回收（李娜 40 天没跟进被收回）、跟进落库、日报从「还没写」到「已填写」 |

## 已完成（期三 · 3B 销售订单与出库）

| 组件 | 位置 | 要点 |
|---|---|---|
| 建表 | `backend/alembic/versions/0006_so_tables.py` | `so_order`（14 列，比参照多 `dept_id` 用于数据范围）/ `so_order_item` + 序列 `seq_so_order_no`；**22 → 24 张表** |
| 状态机 | `app/models/sales.py` | `draft / confirmed / shipped / cancelled` + CHECK；**不抄参照的中文默认值** `'待审核'`（D-014.1） |
| 建单 | `app/services/sales.py` | 金额服务端重算、单价必填、客户名/物料名存快照、同物料不许两行 |
| 出库 | 同上 | 整单：逐行 `FOR UPDATE` → 校验库存 → 扣减 → 写 `inv_movement(out)` → `shipped`；不足整单回滚 |
| 防重复 | 状态校验 + `UNIQUE(ref_type, ref_item_id, type)` | 同一明细不可能写两条 `out` 流水 |
| 权限 | `so:order` / `so:ship` / `so:report` | 仓管**跨部门**出库（跳过数据范围），但订单列表仍看不到别人的单 |
| 经营日报 | `GET /so/report` | 聚合查询：当日单量/金额、出库数/金额、待出库、低库存 + 当日订单列表；**不建表** |
| 前端 | `frontend/src/views/Sales/` | 销售订单（日报卡片 + 新建 + 详情 + 确认/取消）、待出库（明细 + 出库） |
| 种子 | `app/seed/__init__.py` | `SO-20261130-0001` 2157.00 已确认，留给"仓管出库"演示；销售价 = 采购价 × 2（注明不是业务规则） |
| 测试 | `tests/test_sales.py` | **11 个用例**：金额重算、单价必填、出库扣库存、库存不足整单不落、重复出库 409、跨部门出库、数据隔离、日报、403 |
| 真机证据 | `docs/evidence/phase3/so-*.png` | 点「出库」→ IT-001 600→590、IT-002 90→85，两条 `out` 流水 |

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
| 种子数据 | 4 部门 / 4 角色 / 4 账号 / 3 供应商 / 8 物料（2 低库存）/ 2 历史单 / 5 流水 / 2 应付（1 逾期）/ **4 客户（2 私海 2 公海）** / **1 张已确认销售单** |
| Python | uv 托管 3.12.13（PATH 上的 `python` 是 3.13.9，**别用它**） |
| 测试 | `uv run pytest`（**208 条**，约 176 秒）；`uv run pytest -m "not db"` 不连库、秒级 |
| 重灌脚本 | `backend/scripts/reset_demo.py`（清表 + 序列 + 种子）、`backend/scripts/kb_reseed.py`（知识库，要后端在跑）；探针在 `backend/scripts/probe_kb_*.py`，临时脚本在 `backend/.scratch/`（**不进 Git**） |
| 提交 | `main` 与 origin（GitHub）+ gitee（镜像）三方同步；tag `phase2` 已推 |
| 已知坑 | `AGENTS.md` §5（环境 **14** 条）+ **§6（我自己反复犯的 8 条）**，都踩过 |
