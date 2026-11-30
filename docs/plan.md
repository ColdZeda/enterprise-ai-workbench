# 企业 AI 工作台 · 施工计划

> 版本：**v1.1**（v1.0 定版 2026-11-27；v1.1 修正 `pr_receipt` 唯一性，2026-11-29）｜**本文是唯一施工基线**：做什么、什么顺序、什么门槛。
> **改动规则：原地替换，不追加旧文。** 改动理由与还原点写 `docs/plan-changes.md`。
> 冻结件：`..\archive\final-plan-20261127.md`（只读，永不修改）。
> 参照项目副本：`..\ref\fyqy-ai-agent\`（`main` @ `ffe207f`）——任何一页拿不准「它原本有什么」，查这里，**不要凭记忆推断**。
> 审计数据：`..\archive\planning-v1\04-reference-audit.md`（31 表 / 346 字段 / 37 个页面结构）。
> 原则：**功能对等，实现独立，观感不同；AI 能动手，但每一下都在笼子里。**
> **上下文压缩后，先读 `AGENTS.md` §0 的恢复清单。**

---

## 一、定位与边界

### 1.1 一句话定位

> **让 AI 在真实业务单据上「查得到、算得准、改得动、改错能退」。**
> 不是"给 ERP 加 AI 功能"，是"给 AI 加业务约束"。

**「改错能退」的准确表述（v0.3 收窄）**：
**提交前可撤销；已收货未付款可整单撤销（含应付冲销）；已付款只走审计与贷记，不反写金额。**

### 1.2 「AI 工作台」定义（写死，防跑偏）

**AI 工作台 = AI 收件箱**，不是聊天框。

| 分区 | 内容 | 来源 |
|---|---|---|
| **异常** | 库存低于安全线 / 应付逾期 / 单据卡审批超 N 天 | 聚合查询 |
| **待审草稿** | AI 已填好、等人确认的单据 | `ai_draft` |
| **风险** | 供应商报价偏离历史区间 / 同物料多供应商价差异常 | 规则扫描 |

每条可展开：**依据（引用）→ 工具链 → diff → 确认/驳回**。

**风险只有一个权威入口：待办中心。** 合伙人页只保留过滤视图，不维护第二套处置状态。

### 1.3 「功能对等」的定义（v0.3 重写）

> **覆盖参照项目真实可运行的业务能力**，包括 29 个授权菜单、菜单外的消息中心、智能体搭建（3 子页）、批量导入导出；
> **不要求复制表、页面或 140 个端点，也不复制它的缺陷和未实现的伪工作流（如空的节点表）。**

| 交付范围 | 数量 |
|---|---|
| 菜单页 | **22 个页面/详情项**（含 5 个详情/抽屉项） |
| 全局元素 | 1 个 AI 助手浮层 + 站内消息铃铛 |
| 数据表 | **39 张** |
| AI 工具 | **5–6 个**（期二），后续按触点增补 |

**口径统一：菜单项、路由页、详情页、抽屉、Tab、浮层分别计数，不靠"藏进抽屉"减页。**

### 1.4 明确不做

```
不做：多租户切换（enterprise_id 字段保留）· 多语言/国际化 · 移动端 H5
     商城 · 官网 CMS · 销售日报自动推送 · 生产排产/MRP/BOM
     嵌入式报表设计器 · 审批流可视化设计器 · 数据权限按字段细分
     DAG 工作流引擎（v0.3 正式删除，参照项目的节点表本身就是空壳）
     PO/收货/发票三单匹配（P0 只做"申请—收货—应付核对"）
     AI 直接写业务表 · AI 删除任何数据 · AI 审批
```

**批量导入导出不再是"不做"**：按 1.3 的定义，它属于功能对等范围，放期四做最小版（客户 + 物料两个模板）。

---

## 二、技术架构

### 2.1 技术栈（版本全部锁定）

| 层 | 选型 | 锁定版本 | 说明 |
|---|---|---|---|
| 运行时 | Python / Node | **3.12 / 24 LTS** | Node 只负责前端；`engines.node` + CI + Dockerfile 三处同版本 |
| 后端 | FastAPI | **锁定实际版本** | 不写 `0.11x` 这种模糊版本 |
| ORM | SQLAlchemy 2.0 + Alembic | 锁定 | 异步 + asyncpg |
| 校验 | Pydantic v2 | 锁定 | |
| 数据库 | **PostgreSQL** | 16 | **唯一存储，删除 SQLite 降级** |
| 向量 | pgvector | 0.8 | 小数据先用精确检索，不急着上近似索引 |
| 前端 | Vue 3.5.13 + Vite 6.0.7 | **锁 v2.10.0 commit** | 见 2.2 |
| UI / 状态 / 图表 | Element Plus 2.9.2 / Pinia 2.3.0 / ECharts 5.6.0 | 锁定 | |
| **认证** | **PyJWT**（不用 python-jose） | 锁定 | 固定 `alg/iss/aud`，强制 `exp/iat/sub/jti` |
| 模型 | OpenAI 兼容端点 | — | 无 key 确定性降级 |
| 部署 | Docker Compose | — | 3 容器：api / pg / nginx |

### 2.2 与参照项目的差异

| 项 | 参照 | 本项目 | 理由 |
|---|---|---|---|
| 后端 | NestJS + TypeORM | FastAPI + SQLAlchemy | Python 主线 |
| 数据库 | SQLite(dev)/MySQL(prod) | **单一 PostgreSQL** | 省适配层 |
| 向量 | 内存余弦 / Milvus+etcd+MinIO | **pgvector** | 少 3 容器、事务一致 |
| 前端模板 | — | **vue-element-plus-admin v2.10.0（锁 commit）** | v2.10.0 = Vue 3.5.13 + Vite 6.0.7 + Pinia 2.3 + ECharts 5.6，与本方案一致；默认分支已跳到 3.1.0 新栈，不可跟 main |
| 认证 | JWT Bearer | **JWT 存 httpOnly cookie + CSRF** | 见 §6 |
| 测试 | 0 单测 | pytest + vitest | 期一就有 |
| DAG | 有节点表但**不执行** | **不做** | 不复制伪工作流 |

### 2.3 目录结构

```
repo/
├─ backend/
│  ├─ app/
│  │  ├─ core/          config db security deps errors
│  │  ├─ models/         SQLAlchemy 模型（按域）
│  │  ├─ schemas/        Pydantic DTO
│  │  ├─ api/v1/         routers
│  │  ├─ services/       业务规则（状态机/库存/审批/应付/发号）
│  │  ├─ ai/
│  │  │  ├─ gateway.py       LLM 单一出口 + 场景枚举 + 降级
│  │  │  ├─ tools/           registry + 工具实现
│  │  │  ├─ policy.py        ToolPolicy（read/draft/write）
│  │  │  ├─ ledger.py        ai_action 记账
│  │  │  └─ confirm.py       草稿确认/驳回/过期
│  │  ├─ rag/
│  │  └─ seed/
│  ├─ alembic/
│  ├─ tests/
│  └─ pyproject.toml
├─ frontend/
├─ deploy/
└─ docs/
```

---

## 三、数据模型（38 张表）

> 依据：`04-reference-audit.md`。**处置口径改为「对等实现 / 独立设计 / 放弃」**——逐表对照只作**功能覆盖核对清单**，不作实现规格。

### 3.1 与参照的对应关系（31 张 → 28 张）

| 参照表 | 字段 | 处置 | 本项目表 | 说明 |
|---|---:|---|---|---|
| `enterprise` | 9 | 对等实现 | `enterprise` | 保留原名，不叫 `sys_org` |
| `department` | 7 | 对等实现 | `sys_dept` | |
| `sys_user` | 14 | 对等实现 | `sys_user` | 保留 `is_partner` / `is_super` |
| `sys_role` | 8 | 对等实现 | `sys_role` | `menu_codes` 逗号串（见 3.4） |
| `sys_config` | 6 | 对等实现 | `sys_config` | |
| `sys_oper_log` | 14 | 对等实现 | `sys_oper_log` | |
| `sys_notice` | 10 | 对等实现 | `sys_notice` | 消息中心（期四） |
| `crm_customer` | 18 | 对等实现 | `crm_customer` | |
| `crm_follow` | 9 | 对等实现 | `crm_follow` | |
| `crm_daily_report` | 13 | 对等实现 | `crm_daily_report` | |
| `erp_product` | 12 | 独立设计 | `md_item` | 按本项目物料模型重切 |
| `erp_stock_record` | 12 | 独立设计 | `inv_movement` | 正数量 + 类型 + 前后值 |
| `erp_stock_warn` | 9 | 对等实现 | `inv_stock_warn` | |
| `erp_order` | 13 | 对等实现 | `so_order` | 期三 |
| `erp_order_item` | 9 | 对等实现 | `so_order_item` | 期三 |
| `prod_work_order` | 16 | 对等实现 | `prod_work_order` | 期三 |
| `partner_config` | 10 | 对等实现 | `partner_config` | 期三 |
| `partner_settle_rule` | 8 | 对等实现 | `partner_settle_rule` | 期三 |
| `partner_performance` | 11 | 对等实现 | `partner_performance` | 期三 |
| `partner_settle_flow` | 13 | 对等实现 | `partner_settle_flow` | 期三 |
| `partner_risk` | 10 | 独立设计 | `biz_risk` | 改为通用业务异常，加 `source` |
| `kb_document` | 17 | 对等实现 | `kb_document` | 保留 `perm_scope`/`perm_targets` |
| `kb_doc_version` | 10 | **不做** | — | 版本历史已经是 `kb_document` 的 `title + version` 行（`/versions` / `/restore` 在用），再建一张就是同一事实两份存储；见 `plan-changes.md` D-020.1 |
| `kb_chunk` | 8 | 独立设计 | `kb_chunk` | `embedding vector(1024)`，删 `vector_id` |
| `kb_chat_history` | 7 | 对等实现 | `kb_chat_history` | |
| `agent_task` | 11 | 对等实现 | `agent_task` | |
| `agent_exec_log` | 10 | 对等实现 | `agent_exec_log` | |
| `agent_simple`+`agent_advanced`+`agent_advanced_node` | 17+15+8 | 合并 | `agent_config` | **节点表不做** |
| `agent_exec_record` | 12 | 对等实现 | `agent_exec_record` | |

**放弃**：`agent_advanced_node`（参照项目也不执行）。

### 3.2 自建的表（10 张）

| 表 | 说明 |
|---|---|
| `md_supplier` | 参照没有采购，也就没有供应商表 |
| `pr_request` | 采购申请（含 `supplier_id`、`approval_status`、`receipt_status`、`version`、`source_draft_id`） |
| `pr_request_item` | 明细 |
| `pr_approval` | 审批（`attempt_no` + `step`，重提不覆盖历史） |
| `pr_receipt` | 收货单（`status=posted/reversed`） |
| **`pr_receipt_item`** | **收货明细（v0.3 新增，之前缺失）** |
| `fin_payable` | 应付（`source_receipt_id` 唯一） |
| `fin_payment` | 付款（`idempotency_key`） |
| **`ai_action`** | AI 动作台账 |
| **`ai_draft`** | AI 草稿 |

**合计 28 + 10 = 38 张**（原 39 张，`kb_doc_version` 决定不做，见 §3.1 与 `plan-changes.md` D-020.1）。

### 3.3 采购链最小闭合模型（v0.3 核心）

| 表 | 关键字段与约束 |
|---|---|
| `pr_request` | `supplier_id` **必填**；`approval_status / receipt_status / version / total_amount`；`source_draft_id`（手工单可空）；**`UNIQUE(enterprise_id, no)`**；**部分唯一索引** `UNIQUE(enterprise_id, source_draft_id) WHERE source_draft_id IS NOT NULL`（意图明确，只索引 AI 来源单据） |
| `pr_request_item` | `request_id, item_id, qty, unit_price, amount`；`CHECK(qty>0)`、`CHECK(unit_price>=0)` |
| `pr_approval` | `request_id, attempt_no, step, approver_id, action, acted_at`；**`UNIQUE(request_id, attempt_no, step)`**；重提 `attempt_no+1`，不覆盖历史 |
| `pr_receipt` | `receipt_no, request_id, status(posted/reversed), received_at`；**P0 整单一次收货 → 部分唯一索引** `UNIQUE(enterprise_id, request_id) WHERE status='posted'`（撤销掉的那张不占位，否则"撤销后重新收货"不成立。v1.1 修正，见 plan-changes D-005） |
| `pr_receipt_item` | `receipt_id, request_item_id, item_id, qty, unit_cost, amount`；**`UNIQUE(receipt_id, request_item_id)`**；服务层校验属于同一申请 |
| `inv_movement` | **正 `qty` + 明确 `type`**（服务层定方向）；`before_qty/after_qty`；`ref_type/ref_id/ref_item_id`；**来源明细唯一约束防重复入账** |
| `fin_payable` | `supplier_id, source_receipt_id, amount, paid_amount, due_date, status`；**`UNIQUE(enterprise_id, source_receipt_id)`**；**`CHECK(0<=paid_amount<=amount)`** |
| `fin_payment` | `payable_id, amount, paid_at, idempotency_key, status`；付款与应付更新**同事务** |
| `ai_draft` | `version, expires_at, source_snapshot, base_entity_version, status`；确认后由 PR 的 `source_draft_id` 溯源。**`canonical_payload_hash` P0 不做**（见 5.3） |

**通用规则**

- `TIMESTAMPTZ` 存 UTC；业务日/逾期按 `Asia/Shanghai` 转换
- 金额 `NUMERIC(18,2)`，单价 `NUMERIC(18,4)`，数量 `NUMERIC(18,3)`
- **总额由服务端 `Decimal` 从明细重算，不信任客户端**
- **外键一律单列**（`item_id` / `supplier_id` / `request_id`…），**不建 `(enterprise_id, id)` 组合外键**（理由见 3.5）
- **单号禁止 `COUNT(*)+1`**：按企业/日期原子发号（PG `SEQUENCE` 或号段表），并保留唯一约束
- 所有业务引用默认 `ON DELETE RESTRICT`

### 3.4 三个已知取舍

| 项 | 决定 | 说明 |
|---|---|---|
| `role_ids` / `menu_codes` 逗号串 | 保留 | 但**不宣称"成本接近零"**：需处理去空格、非法 ID、多角色并集、删除引用 |
| `enterprise_id` | 字段保留，**明确为单租户演示字段** | 见 3.5 |
| 库存存储 | `md_item.stock_num` + 流水 `before/after` | 列表页直读字段；每日一致性校验，**不一致只告警不自动修** |

### 3.5 单租户的边界（v0.4，写清楚不做承诺）

> **本期按单租户实现。权限通过明确的领域查询、服务层校验和测试保证；
> 不宣称已经具备完整多租户数据库隔离。**

| 做法 | 说明 |
|---|---|
| `enterprise_id` 字段保留 | 仅作结构预留，值恒为 1 |
| 外键一律单列 | 不建 `(enterprise_id, id)` 组合唯一键/组合外键（单租户下防的是不会发生的问题，代价是 39 张表的 DDL + ORM + 迁移复杂度） |
| 服务层显式校验引用归属 | 每次写入前校验被引用对象存在且属于当前数据域 |
| 权限负向测试 | 跨数据域的读/写/工具调用都要有拒绝用例 |

**不把"全局 base repository 自动过滤"当万能防线**——它难以可靠覆盖原生 SQL、复杂 join、批量写入、后台任务和显式绕过查询。多租户隔离是将来独立立项的事：先做数据完整性检查，再设计迁移。

---

## 四、状态机与业务规则

### 4.1 状态按维度拆分（v0.3 重写）

单轴状态无法承载部分收货和付款，拆成三个维度：

```
approval_status = draft / pending / approved / rejected / cancelled
receipt_status  = none / partial / full        （P0 只用 none / full）
payable.status  = unpaid / partially_paid / paid / void
```

| 规则 | 内容 |
|---|---|
| 可编辑 | 仅 `draft`；`rejected` 重提须显式回 `draft` 并 `version+1` |
| 审批阈值 | `total_amount > 5000` 标记需二级（P0 仍单级，字段预留） |
| 收货前置 | 仅 `approval_status=approved` 且 `receipt_status=none` |
| 收货副作用 | 同事务：收货单+明细 → 锁物料 → 更新 `stock_num` + 写流水 → 建应付 → `receipt_status=full` |
| **撤销收货** | **仅未付款**，且三个条件同时满足：`payable.status = unpaid` **且** `paid_amount = 0` **且** 不存在已生效的 `fin_payment`（不能只看 status）。同事务：反向流水 → 收货 `reversed` → 应付 `void` → PR 回 `approved`。**部分付款后不自动撤销**，走红冲/贷记（P2） |
| 付款状态 | 由 `fin_payable` 决定，**不改采购审批状态** |
| 删除 | `posted` 之后不允许删除，只能撤销/红冲 |

### 4.2 库存变动

| 业务 | 时机 | 变化 |
|---|---|---|
| 采购入库 | 收货时 | `stock_num +`，写 `inv_movement(type=in)` |
| 收货撤销 | 撤销时 | `stock_num -`，写 `inv_movement(type=reverse)` |
| 销售出库 | 下单预占 → 出库实扣 | `reserved_num` → 出库 `stock_num -`（P1） |
| 生产领料 | 领料时 | `stock_num -`（P1） |
| 盘点调整 | 调整时 | `type=adjust`，**仅用于盘点，不得冒充撤销收货** |

`inv_movement.qty` **恒为正数**，方向由 `type` 决定，避免"带符号 + 类型"双重取反。

### 4.3 申请—收货—应付核对（不是三单匹配）

```
PR 明细总额  ==  收货明细总额  ==  应付金额
```

P0 只做这三者核对。**真正的 PO—收货—发票三单匹配移出 MVP**（需要 PO、发票及明细、数量/金额容差与异常处理）。

### 4.4 三条事务

**① 确认 AI 草稿**
```
锁草稿 → 校验 version / status / expires_at
  → 重验当前用户、账号状态、功能权限、数据范围
  → 校验依据变化（库存/价格/供应商换了标 stale）
  → 服务端重算 diff（不采信客户端回传）
  → 创建 pr_request(draft) + 明细
  → 回写 draft.status / action.review_status
commit
```
**调 LLM 绝不放在事务内。**

**② 收货**
```
锁合法 PR → 建收货+明细 → 按固定顺序锁物料（防死锁）
  → 更新 stock_num + 写流水 → 建应付 → receipt_status=full
commit
```
并发、重试均不得重复入账（靠 `UNIQUE(enterprise_id, request_id)` + 幂等键兜底）。

**③ 撤销收货**
```
仅未付款；锁收货、应付、物料 → 反向流水 → receipt=reversed → payable=void → PR 回 approved
commit
```

### 4.5 回滚分级（写进 README）

| 阶段 | 允许的回退 |
|---|---|
| AI 草稿已生成、PR 未提交 | 撤销草稿，留补偿记录 |
| PR 已提交待审 | 撤回审批，回 draft |
| 已审批、未收货 | 取消 PR |
| **已收货、未付款** | **整单撤销（反向流水 + 应付 void）** |
| 已付款 | 走退款/贷记，**不反写金额** |

---

## 五、AI 执行层

### 5.1 工具清单（期二 5–6 个，按需求增补，**不设硬上限也不凑数**）

| # | 工具 | policy | 用途 |
|---|---|---|---|
| 1 | `query_stock` | read | 库存、在途、安全线 |
| 2 | `query_supplier` | read | 供应商与评级 |
| 3 | `query_price_history` | read | 近 N 次采购价 |
| 4 | `query_pending_requests` | read | 在途采购申请 |
| 5 | `draft_purchase_request` | draft | 生成草稿 |
| 6 | `revise_draft` | draft | 改草稿，产生 diff |

**已删除 `submit_draft`**（与状态机矛盾）。**没有 write、没有 delete、没有 approve。**

**工具约束（v0.3 改法）**——不用"每触点 ≤3 个"这种数字，改成实质性约束：

| 约束 | 内容 |
|---|---|
| 职责不重叠 | 新增工具必须说明它替代/合并了哪个现有工具的哪个参数 |
| schema 明确 | 每个工具声明 input schema、所需权限、数据域、审计字段 |
| 运行预算 | **单次运行最多 6 轮工具调用、总超时 30s、token 预算上限** |
| 粒度 | 面向"业务动作"，不是"数据库操作" |

### 5.2 ToolPolicy

| 档 | 行为 | 审计 |
|---|---|---|
| `read` | 直接执行，**但必须做行级数据权限** | `ai_action(execution_status=succeeded)` |
| `draft` | 只写 `ai_draft`，不碰业务表 | `ai_action(review_status=pending)` |
| `write` | **不实现**，代码里 `raise PermissionError` | — |

策略由**服务端 registry** 决定，不接受模型指定。

### 5.3 草稿确认协议（v0.3 新增）

| 要求 | 做法 |
|---|---|
| 版本 | `ai_draft.version`，每次修改 +1 |
| 过期 | `expires_at`（默认 24h），过期不可确认 |
| 依据快照 | `source_snapshot`（库存/价格/供应商值），确认时比对，变了标 `stale` |
| 防篡改 | **P0 不做 `canonical_payload_hash`**。真正的防线是：不接受客户端回传 payload、服务端 DTO 校验、权限检查、版本控制、事务。若 P1 要加，先固定规范（递归 key 排序 / Decimal 定点转字符串禁止过 float / null 与缺省规则 / UTC RFC3339 / 明细按 `line_no` 排序 / 记录 `schema_version`+`canonicalization_version`+`hash_alg`）并补测试样例 |
| 防重复 | 客户端只提交 `draft_id + version + idempotency_key`；冲突返回 **409** |
| 权限重验 | 确认时重查用户状态、功能权限、目标数据范围 |
| 溯源 | 生成的 `pr_request.source_draft_id` 唯一 |

### 5.4 `ai_action` 状态拆分

```
execution_status = running / succeeded / failed
review_status    = not_required / pending / confirmed / rejected / expired / cancelled
```

字段另含：`trace_id, user_id, intent, tool_name, args, policy, result, model, provider, fallback_reason, prompt_tokens, completion_tokens, cost_ms, sequence, confirmed_by, confirmed_at`

### 5.5 AI 网关与降级

业务代码一律不直接调模型，只能经 `gateway.complete(scene, prompt, payload)`：

1. 读配置 → 2. 无 endpoint 走 `RuleEngine(scene, payload)`，`provider=rule` + `fallback_reason` → 3. 有 endpoint 失败/超时同样降级 → 4. 无论哪条路都写 `ai_action`

**降级说明**：无 key 时浮层切成「**建议卡 + 表单**」，演示动线不变（AI 不参与决策）。
**知识库降级不得称"等价语义检索"**：无可用 embedding 时走受限关键词检索，并显式标注降级来源。

### 5.6 双轨写入纪律

- 业务列（`ai_analysis` / `ai_suggest` / `ai_tip` 等）：用于展示、筛选、当前状态
- `ai_action`：不可变审计、参数、工具链、成本

规则：**每个业务 AI 结果带 `ai_action_id` + `generated_at`；只由同一应用服务写入，禁止各处自行更新。**

---

## 六、权限与安全

### 6.1 三层权限

| 层 | 机制 |
|---|---|
| 功能权限 | `sys_role.menu_codes` + FastAPI 依赖（可绑多个码，任一即可，等价参照的 `@RequireMenu`） |
| 数据权限 | `sys_role.data_scope`（1 本人 / 2 本部门 / 3 全企业），服务层统一收口 |
| 工具权限 | 每个工具映射到菜单码，调用前校验 |

**所有列表、详情、写操作、AI 工具、文档检索都必须过数据权限，不能只过滤列表。**

### 6.2 数据权限收口

```python
def apply_scope(stmt, user, owner_field="owner_id"):
    if user.is_super or user.data_scope >= 3: return stmt
    if user.data_scope == 2: return stmt.where(owner_field.in_(dept_user_ids(user)))
    return stmt.where(owner_field == user.id)
```

**禁止裸 `select()`。**

### 6.3 认证与安全（v0.3 重写）

| 项 | 做法 |
|---|---|
| Token | **PyJWT**，固定 `alg`、校验 `iss/aud`、强制 `exp/iat/sub/jti` |
| 存储 | JWT 放 **httpOnly cookie**：`__Host-` 前缀、`Secure`、`SameSite=Lax`、`Path=/`、无 `Domain` |
| CSRF | 写请求校验 CSRF token + `Origin` + `Fetch Metadata` |
| 会话撤销 | 退出 / 改密 / 禁用 → 服务端 `jti` 拉黑 + refresh session 失效 |
| 同源 | 开发用 Vite `/api` 代理；生产由 Nginx 同源承载前端与 API → **不需要 CORS，不需要 `SameSite=None`** |
| 密码 | bcrypt / argon2，登录失败限流 |

### 6.4 角色预设（4 个）

| 角色 | 数据范围 | 菜单 |
|---|---|---|
| 管理员 | 全企业 | 全部 |
| 采购 | 本部门 | 待办/物料/供应商/采购/库存/知识 |
| 销售 | 本人 | 待办/客户/跟进/分析/知识 |
| 仓管 | 本部门 | 待办/物料/库存 |

---

## 七、五期排期（v0.4，验收推进，无 deadline）

> 口径：熟悉 FastAPI/Vue，独立设计、编码、联调、测试、修缺陷。

### 期一 · 人工闭环 + 工程基线 —— **150–230h**

| 交付 | 内容 |
|---|---|
| 工程基线 | PostgreSQL-only、Alembic（async 模板 + CI 升降级测试）、uv、pytest、CI、种子数据、备份恢复演练、日志脱敏扩展、时区（UTC + 业务日） |
| 安全 | PyJWT + Cookie + CSRF + 会话撤销 |
| 主数据与权限 | 组织、RBAC、数据权限、供应商、物料 |
| **采购链** | 采购申请（多明细）、单级审批、**整单收货 + 收货明细**、库存（余额+流水）、应付、**未付款收货整单撤销** |
| 验收 | 手动走完「申请→审批→收货→库存+N→生成应付」；**同时有并发、重复请求、越权测试**；迁移可升降 |

### 期二 · 采购补货 AI —— **100–160h**

| 交付 | 内容 |
|---|---|
| 网关 | gateway + 场景枚举 + 确定性降级 |
| 工具 | 5–6 个（见 5.1）+ 服务端 registry + ToolPolicy |
| 草稿 | diff、依据、确认、驳回、过期、权限重验、并发幂等、`canonical_payload_hash` |
| 界面 | 待审草稿箱 + AI 动作详情 + 全局浮层 |
| 验收 | 一句话 → 查库存查价 → 草稿 → 看 diff → 确认落库；驳回、过期、409 冲突、越权全部有测试；**无 key 仍能演完整条链** |

**期二结束即形成「求职展示版」。**

### 期三 · 主要业务域（分 3A / 3B / 3C 三次验收）—— **185–290h**

| 子期 | 内容 | 独立验收出口 |
|---|---|---|
| **3-前置** | 人工业务链界面：采购申请（列表/新建/详情/提交流程）→ 审批 → 收货 → 库存 → 应付付款 | 不用任何 API 手调就能把一张单从建到付款走完 |
| **3A-1** | KB：文档上传/切片/权限/版本恢复/问答/拒答 | 知识库能问答且能拒答，引用可展开 |
| **3A-2** | CRM：客户/公海/跟进/日报 | 公海回收定时任务跑通，客户可认领/释放 |
| **3B** | 销售订单 + 出库 + 经营日报 + **应付与付款页（含付款幂等）** | 下单→出库→库存减→可付款 |
| **3C** | 生产工单 + 合伙人 5 tab + 风险扫描 + 智能体任务 + 站内消息 | 工单完工入库，分利可算 |

> **3-前置** 是期三开始时补上去的（原因见 `plan-changes.md` D-009.1）：§1.4 的验收顺序是
> 「正确的人工业务链 → 受控的 AI 写路径 → 扩功能覆盖」，期二做完了第二条，第一条还没有界面。
> 工时并入 3B 的 60–95h，不额外加总。

> 3A 内部 KB 与 CRM **各自有验收出口**，不合并成一次"中验收"。
> 工时分配建议：3A-1 70–110h、3A-2 40–60h、3B 60–95h、3C 55–85h（合计 225–350h，按实际校准；此处下限按 185h 计已含复用）。
> **批量导入导出随所属领域在期三验收**，且它不是普通 CRUD：涉及解析、编码、错误行报告、权限、公式注入（CSV `=`/`+`/`-`/`@`）、大小限制、失败策略。

### 期四 · 补齐与交付 —— **80–130h**（部署改可选，实际投入约 30–50h，见 D-012）

| 交付 | 内容 |
|---|---|
| 补齐 | 智能体搭建 3 子页（**高级智能体只做真实固定链，不做 DAG**；若要节点执行须单独立项） |
| 加固 | 附件安全、依赖扫描、E2E |
| 交付 | **本地三容器可起**（一条命令起前端 + 后端 + 库）；**2C2G 只验 `remote` 档**（冷启动/上传/检索）；README |

> 服务器上一律 `EAW_EMBED_PROVIDER=remote` + `EAW_RERANK_PROVIDER=remote`：2C2G 只跑
> FastAPI + PostgreSQL + pgvector，模型算力在 API 侧。**三档 provider 就是为这件事存在的**——
> 同一套代码，dev 全本地、服务器全远程、无模型机器降级 `off`。

### 期五 · 展示包（**部署可选后，这是唯一的对外出口**）—— **50–70h**

| 交付 | 内容 |
|---|---|
| 演示 | **本机一条命令起全栈**（`scripts/demo_up.ps1`：库 → 迁移 → 种子 → 知识库重灌 → 前后端）；90 秒演示脚本、录屏、种子数据打磨 |
| 评测 | 题量扩展至 30/30/15 **改可选**：现有 20 题探针 + 66 个 KB 用例已能说清检索结论 |

> 期五的验收标准改成：**任何人拿到仓库，15 分钟内能在这台机器上点完全部动线**，
> 不再要求"有一个线上 URL"（部署可选的后果，见 D-012）。
> **期二结束就形成可展示作品**，期五只是把展示打磨到更好。不要等到期五才第一次对外。

### 工时三档（不制造假精确）

| 档 | 规划值 | 触发条件 |
|---|---|---|
| 乐观 | **约 570h** | 熟悉 FastAPI/Vue；通用权限与 CRUD 很快稳定；模型、embedding、解析器顺利；无重大状态返工 |
| **最可能** | **约 700h** | 每期有正常返工；Cookie/RBAC、RAG 权限、采购补偿、模板改造和端到端联调都消耗实际时间 |
| 悲观 | **约 900h** | 采购状态/分利规则返工；文档解析与导入兼容问题较多；定时任务重复执行；模型输出不稳定；前端权限与 2C2G 部署反复暴露问题 |

- 各期下限之和为 **565h**，乐观值不得低于此数
- **期一覆盖库存、应付、权限的核心测试是基线，不是"推向悲观端的可选工作"**
- 真正的三单匹配、部分收货、退款、DAG、完整多租户**都不在上述估算内**；加入须重新估期，不能沿用 900h
- **期一、期二完成后，用实际工时和缺陷率重新校准后续预算**

> **最终原则：先验收"正确的人工业务链"，再验收"受控的 AI 写路径"，最后才扩展功能覆盖。
> 页数、表数、工具数都不是验收目标。**

---

## 八、工程规范

### 8.1 质量门禁

| 项 | 工具 | 门禁 |
|---|---|---|
| 后端 lint / 类型 | ruff / mypy strict | CI 必过 |
| 后端测试 | pytest + pytest-asyncio | 核心路径场景验收（覆盖率不替代） |
| 前端 lint / 类型 | eslint / prettier / **vue-tsc** | CI 必过 |
| 前端测试 | vitest | 关键组件 |
| CI | GitHub Actions：lint → test → build → 迁移升降级 | PR 必过 |

### 8.2 非功能需求（v0.3 新增）

| 项 | 要求 |
|---|---|
| 并发 | 库存、审批、草稿确认、发号、付款全部有幂等设计 |
| 迁移 | 空库 `upgrade head` + 必要 `downgrade` 进 CI；autogenerate 人工复核 |
| 备份 | `pg_dump` + 上传目录备份 + 恢复演练 + 保留周期 |
| 时区 | DB 存 UTC，业务日/逾期按 `Asia/Shanghai` |
| 附件 | 扩展名/MIME/大小限制、随机存储名、路径穿越防护、访问鉴权、卷备份 |
| 脱敏 | 密码、Cookie、Authorization、模型密钥、prompt、工具参数、base64、客户隐私、供应商报价 |

---

## 九、部署

> **部署已降为可选**（D-012）：本节三容器按「本地一条命令能起」做；服务器只验 `remote` 档。

### 9.1 三容器

```yaml
services:
  db:  postgres:16 + pgvector
  api: python:3.12-slim + uv sync --locked --no-dev + uvicorn
  web: nginx:alpine + 静态构建产物
```

> 内存占用**待实测**：需计入 PG 实际运行、embedding、文档解析与系统占用，不能按镜像大小估算。

### 9.2 环境矩阵

| | dev | prod |
|---|---|---|
| DB | docker PG | docker PG（**无 SQLite**） |
| 模型 | 无 key → 规则降级 | 真实 key |
| 知识库 provider | `local`（`bge-m3` + `bge-reranker-v2-m3`） | `remote`（百炼 API，D-012.3） |
| 文件 | 本地卷 | 本地卷 |
| 前端 | vite dev | nginx 静态 |

### 9.3 种子数据

3 供应商 / 8 物料（2 个低于安全线）/ 2 张历史采购单 / 5 笔流水 / 1 条逾期应付 / 6 份知识库文档 / 4 个客户（2 私海 2 公海）/ 1 张已确认销售单 / 4 个演示账号。

---

## 十、评测

| 类型 | 题量 | 指标 |
|---|---|---|
| 问答 | 30 | top-5 命中、引用准确、**拒答正确** |
| 操作 | 30 | 工具选择、参数抽取（数量/供应商/日期）、**误操作率** |
| 越权 | 15 | 低权限用户请求建单 → 必须拒绝 |

**定位为 smoke eval，不支撑质量结论。** 判分规则先定、模型与 prompt 版本固定、失败样例保留；**不得同一批题反复调参后再报分。**

---

## 十一、风险

| # | 风险 | 应对 |
|---|---|---|
| 1 | 采购链/收货/应付边界未定 → 返工 | §4 已定，开工前复核 |
| 2 | 并发与幂等缺失 | 唯一约束 + 行锁 + 幂等键，期一就测 |
| 3 | 草稿确认漏洞 | §5.3 协议，期二第一天测 |
| 4 | 状态维度混用 | approval / receipt / payable 三轴分离 |
| 5 | 范围膨胀 | 1.3 功能对等定义 + 1.4 不做清单 |
| 6 | 无 deadline 导致无限打磨 | 五期验收推进，每期可演示 |
| 7 | 参照过度导致"像" | 每期结束对比截图，逐页问"哪里像" |
| 8 | 体量低估（565–900h） | 期二结束先做展示版，其余按周推进；期一/期二后按实际工时校准 |

---

## 十二、技术决定记录

### 12.1 已定

| # | 决定 | 定稿 |
|---|---|---|
| 1 | 库存扣减时机 | 采购收货时 `+`；撤销时反向流水 |
| 2 | 审批阈值 | 5000 元，P0 单级 + 字段预留 |
| 3 | 单仓 / 多仓 | 单仓（字段预留） |
| 4 | 销售模块进 P0 | 不进，期三 |
| 5 | 合伙人进 P0 | 不进，期三 |
| 6 | AI 工具调用 | 真 function calling |
| 7 | 无 key 降级 | 建议卡 + 表单，动线不变 |
| 8 | 助手 vs 知识库 | 两个入口 |
| 9 | SQLAlchemy | 异步 asyncpg |
| 10 | 前端模板 | **vue-element-plus-admin v2.10.0，锁 commit** |
| 11 | 审批人 | 任意有 `purchase:approve` 权限者 |
| 12 | 入库纠错 | **未付款整单撤销**（反向流水 + 应付 void） |
| 13 | 认证 | httpOnly cookie + CSRF + **PyJWT** |
| 14 | 包管理 | uv（`--locked --no-dev`） |
| 15 | 部署 | 先本地，期四上 2C2G 并实测 |
| 16 | Node 版本 | 24 LTS（三处锁同版本） |
| 17 | DAG | **不做** |
| 18 | 三单匹配 | **移出 MVP**，改「申请—收货—应付核对」 |
| 19 | 部分收货 | P0 整单一次，`receipt_status` 预留 |
| 20 | 工具数量 | 不设硬上限，按实质性约束（5.1） |
| 21 | 单租户边界 | 不建组合外键；**不宣称具备完整多租户隔离**（见 3.5） |
| 22 | `canonical_payload_hash` | **P0 不做**；P1 若要加，先定规范（5.3） |
| 23 | 撤销收货判断 | `payable.status=unpaid` **且** `paid_amount=0` **且**无已生效 `fin_payment`；否则 **409**，走人工贷记/退款 |
| 24 | 退款 | **不给 `fin_payment` 加 `refund` 状态**。退款是独立业务事件，将来用独立退款记录或明确业务类型 + 关联，不当作付款生命周期的下一态 |
| 25 | 工时 | **565 / 700 / 900** 三档；乐观值不得低于各期下限之和 565h |
| 26 | `source_draft_id` 唯一性 | 部分唯一索引 `WHERE source_draft_id IS NOT NULL` |

### 12.2 默认值

| 项 | 值 |
|---|---|
| 金额口径 | 不含税明细合计 |
| 单据号 | `PR-YYYYMMDD-0001`，原子发号 |
| 采购申请数据权限 | 按 `dept_id` |
| 单价精度 | `NUMERIC(18,4)` |

### 12.3 开工后再定

| 项 | 何时定 |
|---|---|
| 部分收货的接口与 UI | 期二后 |
| 分利规则的条件表达式 | 期三 |
| 文档级权限是否启用 | 期三 |

---

*开工后变更走「追加 `plan-changes.md` → 升版本号」，不覆盖历史。*

## 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-11-26 | v0.1 | 初稿 |
| 2026-11-26 | v0.2 | 基于审计重写 §3：表数 21→38；修正库存存储、多租户、用户角色；新增 §12 |
| 2026-11-26 | **v0.3** | 采纳外部审计二审：①采购链补 `supplier_id`/`pr_receipt_item`/唯一约束（39 表）②新增 §3.3 最小闭合模型、§4.4 三条事务、§4.5 回滚分级 ③状态拆 approval/receipt/payable 三轴 ④删除 `submit_draft`，`ai_action` 拆 execution/review ⑤草稿确认协议（version/expires/409）⑥认证换 PyJWT + CSRF + 会话撤销 ⑦删 SQLite、删 DAG、三单匹配改名移出 ⑧工具约束改为实质性约束 ⑨四期重排 ⑩补 §8.2 非功能需求 ⑪「功能对等」重新定义 |
| 2026-11-27 | **v0.4** | 采纳三审收口：①新增 §3.5 单租户边界（不建组合外键、不宣称完整隔离）②`canonical_payload_hash` P0 不做 ③撤销收货改为三条件判断，否则 409 走人工贷记；`fin_payment` 不加 refund 状态 ④`source_draft_id` 改部分唯一索引 ⑤期三拆 3A-1/3A-2/3B/3C 四次独立验收 ⑥期四 80–130h，新增期五「展示包」50–70h，并明确**期二结束即可展示** ⑦工时改 565/700/900 三档（修正 v0.3 中「480h 乐观值低于各期下限 565h」的算术错误）⑧新增最终验收原则：先人工链、再 AI 写路径、最后扩功能；页数/表数/工具数不是验收目标 |
| 2026-11-29 | **v1.1** | 施工中修正：§3.3 `pr_receipt` 唯一约束改为**部分唯一索引**（`WHERE status='posted'`）。原写法与 §4.1「撤销后 PR 回 approved」矛盾——撤销掉的那张仍占唯一键，重新收货必撞。理由与还原点见 `plan-changes.md` D-005.1 |

---

## 附录 A · 参照页面取舍（29 → 22）

> 参照项目有 **29 个授权菜单叶子**（另有菜单外的消息中心、智能体搭建 3 子页、批量导入导出，一并纳入范围）。
> 合并原则：**功能零丢失，只合并入口、调整归属、改换命名。**

| 模块（本项目命名） | 本项目页面 | 对等参照页 |
|---|---|---|
| **待办** | 待办中心（异常/待审/风险三区） | 今日待办与经营简报 |
| | 全局 AI 助手浮层（不占菜单） | 企业AI助手 |
| **组织** | 部门 · 员工 · 角色（含数据权限三色标签） | 部门·员工·角色与权限 |
| | （合伙人身份开关并入员工页） | 组织→合伙人设置 |
| **采购与库存** | 物料 · 供应商（自建）· 采购申请 · 库存 | 产品档案·库存管理 |
| **销售** | 客户（含公海 tab）· 跟进 · 销售分析（日报/趋势/经营） | 客户·公海·跟进·销售日报·销售统计·经营日报 |
| | 销售订单（期三） | 订单管理 |
| **生产** | 生产工单 | 生产工单 |
| **合伙人** | 合伙人（分权/分利/业绩/结算 4 tab） | 分权·分利规则·业绩台账·结算流水 |
| **知识** | 文档（含上传）· 知识库问答 | 文档列表·上传导入·知识库问答 |
| **智能体** | 智能体任务（日志走抽屉） | 智能体任务·执行日志 |
| **设置** | 企业配置 · 模型配置 · 日志（AI 台账/操作日志双 tab） | 企业配置·大模型参数·日志管理 |
| **新增（参照没有）** | **待审草稿箱** · **AI 动作详情/diff** | — |
| **期四** | 智能体搭建 3 子页 · 消息中心 · 批量导入导出 | 同左 |

**注意事项**

- 风险预警**只保留待办中心一个权威入口**，合伙人页不再保留独立的"风险"tab（避免两套处置状态）
- 审批只做单级 P0，不做可视化审批流设计器
- 高级智能体只做真实固定链，**不做 DAG**（参照的节点表本身不执行）

---

## 附录 B · 参照项目关键结论（一句话版）

> 完整拆解见 `archive/planning-v1/01-reference-teardown.md`，字段字典见 `04-reference-audit.md`。

| 参照项目**有**（我们做对等实现） | 参照项目**没有**（我们自建） |
|---|---|
| 9 模块 / 29 菜单页 / 40 个 vue | **采购链**（申请/审批/收货） |
| 31 张表 / 346 字段 | **财务表**（应付/付款，一张都没有） |
| 多租户字段（每表 `enterprise_id`） | **独立审批表**（只有 `order_status` 字段） |
| RBAC：菜单码 + 三级数据权限 | **供应商 / 物料 / 仓库主数据** |
| 知识库：文档/切片/版本/问答（真 RAG，topK=5，余弦） | **工具调用**（应用内 AI 一个工具都调不了） |
| **7 个列级 AI 字段**（`ai_analysis`/`ai_suggest`/`ai_auto_content`/`ai_advice`×2/`ai_tip`/`ai_warn_msg`） | **AI 动作台账**（无 `ai_action`） |
| AI 网关 + 11 个场景 + 规则降级 | **DAG**（有节点表但不执行，属伪工作流） |
| 日志脱敏（password/api_key/file_base64/secret） | 统一 token / 成本 / prompt 版本观测 |
| 0 个单测（**我们补 pytest + vitest + CI + vue-tsc**） | —— |

**三个判断**

1. 参照是**产品完成度高、AI 只读**的系统；AI 能说话，但一个字节的业务数据都改不了。
2. 它的"智能体"是装饰：节点表存在、UI 能配、运行时从不读取。
3. 我们的差异化不在"AI 更聪明"，而在 **AI 能动手 + 每一下可控**（草案 / 人审 / 台账 / 撤销）。

---

*本文档为施工基线。冻结件在 `..\archive\final-plan-20261127.md`；定案前的 4 份讨论稿在 `..\archive\planning-v1\`。*
