# phase3 — 主要业务域

> 对应 `docs/plan.md` §7「期三」。阶段结束封口。
> 期二已封口（含前端五件），本期第一段是**补人工业务链的界面**——原因见 `plan-changes.md` D-009。

## 目标

**人能靠自己把整条链走完**：建单 → 提交 → 审批 → 收货 → 库存变化 → 应付 → 付款。
期二证明了"AI 能在笼子里下手"，这一期要证明"人不用 AI 也能干完同一件事"。

`plan.md` §1.4 的验收顺序是「正确的人工业务链 → 受控的 AI 写路径 → 扩功能覆盖」。
期二把第二条提前做了，第一条却一个界面都没有——所以本期先补它。

## 开工动作

1. 读 `AGENTS.md` §1（红线）、`docs/plan.md` §4（业务规则）与 §7 期三清单。
2. 界面只调**已有接口**；需要新接口就说明为什么后端缺这一环，先记 `plan-changes.md`。
3. 每个页面都要在真实浏览器里点一遍，不只 `ts:check` 过。

## 任务

### 3-前置 · 人工业务链界面（不在原 plan 的期三清单里，见 D-009）

- [x] 采购申请列表：状态筛选（草稿/待审批/已通过/已驳回/已取消）、分页、来源标记（人工/AI 草稿）
- [x] 新建申请表单：供应商 + 多行明细（物料/数量/单价可空/备注）+ 理由；合计仅预览，落库服务端重算
- [x] 详情抽屉：三轴状态、时间线（创建/提交/审批/取消）、明细、`source_draft_id` 溯源
- [x] 流程动作：提交审批 / 取消 / 删除草稿 / 退回草稿，**全部带 `version`**（409 不静默覆盖）
- [x] 审批页：默认只列待审批，通过/驳回带审批意见，意见落 `pr_approval`
- [x] 收货页（整单收货 + 撤销收货），库存流水随之可见
- [x] 库存页（物料列表 + 低于安全线 + 流水）
- [x] 应付页（列表 + 逾期高亮；只读）
- [x] 付款动作（写 `fin_payment`，幂等）——新增 `POST /fin/payables/{id}/payments`，见 `plan-changes.md` D-010

> 3-前置 四段全部完成：采购申请 → 审批 → 收货 → 库存 → 应付 → 付款。
> 整条人工链现在**不用任何 API 手调**就能走完。

### 3A-1 · KB 知识库（完成，2026-11-30）

出口：知识库能问答且能拒答，引用可展开——**三条全部达成**，证据见文末第四段。

- [x] 建表 `kb_document` / `kb_chunk`（`vector(1024)` + HNSW 索引），迁移 0004 升降各跑一遍
- [x] provider 三档 `local` / `remote` / `off`，向量与精排各自独立；失败**显式抛异常**由检索层降级
- [x] 切片：标题层级为边界 + 段落优先装块 + 超长按句切 + overlap 60 + **代码块整体保留**
- [x] 解析：md / txt（含 GBK 回退）/ docx（Heading → markdown）/ pdf（逐页 + 页码，不做 OCR）
- [x] 入库**两段式**：事务 A 落文档与切片 → 关事务调模型 → 事务 B 回写向量；模型调用不进事务
- [x] 检索与拒答：召回 20 → 精排 → 阈值 0.5 判拒；降级链 local → remote → off（字符二元组关键词）
- [x] 引用可展开：每块带 `section_path`，前端抽屉显示原文与章节
- [x] 版本恢复：同名重传按内容哈希判重 → 版本 +1 → 旧版只读可回滚 → **检索只认 `is_current`**
- [x] 接口 7 个（上传/列表/详情/重灌/问答/版本列表/回滚）+ 前端两页
- [x] 真机验证：浏览器点过列表、切片抽屉、问答、历史版本回滚；截图在 `docs/evidence/phase3/kb-*.png`

### 3A-2 · CRM（完成，2026-11-30）

出口：公海回收定时任务跑通，客户可认领/释放——**两条全部达成**，证据见文末第五段。

- [x] 建表 `crm_customer` / `crm_follow` / `crm_daily_report`，迁移 0005 升降往返各跑一遍
- [x] 公海语义：`is_public` + `owner_user_id`，CHECK 约束保证「公海无归属、私海必有归属」
- [x] 认领**先到先得**：`UPDATE ... WHERE is_public RETURNING id`，并发时后手拿到 0 而不是报错
- [x] 释放：非超管只能放自己的客户（放别人的返回 0，不是越权成功）
- [x] 回收定时任务：闲置天数可配（默认 30 天），`pg_try_advisory_lock` 保证多进程只跑一次
- [x] 跟进：写 `crm_follow` 并回写客户的 `last_follow_time` / `contact_time` / `next_follow_time`
- [x] 日报：一天一条，重复保存覆盖，只能写自己的
- [x] 接口 11 个（客户列表/新建/改/详情/释放/认领/跟进/跟进列表/日报读/日报写/手工回收 + 统计）
- [x] 前端三页：客户列表（详情抽屉 + 跟进）、客户公海（认领 + 手工回收）、销售日报
- [x] 权限：新增 `crm:customer` / `crm:public` / `crm:follow` / `crm:daily` 四个菜单码，销售角色终于有活了
- [x] 真机验证：认领 / 回收 / 跟进 / 日报落库，截图在 `docs/evidence/phase3/crm-*.png`

> 与参照项目的两处**故意不同**：不做 `intention_score` / `ai_analysis` / `ai_suggest` /
> `ai_auto_content` 四个 AI 字段（模型输出不许直写业务表）；不做物理删除（客户删了跟进就断链）。
> 理由见 `plan-changes.md` D-013。

### 3B · 销售订单 + 出库 + 经营日报 + 应付付款页（完成，2026-11-30）

出口：下单 → 出库 → 库存减 → 可付款。**前三级链已跑通**；"可付款"这一段是 3-前置 就做完的
应付付款页（D-010），两侧共用同一张 `fin_payable`。

- [x] 建表 `so_order` / `so_order_item` + 序列 `seq_so_order_no`，迁移 0006 升降往返各跑一遍
- [x] 状态机 `draft → confirmed → shipped`（`cancelled` 可从中途进入，已出库不能取消）
- [x] 建单：金额服务端重算、销售单价必填、客户与物料名存快照、同物料不许两行
- [x] 出库：整单、逐行 `FOR UPDATE` 锁物料、库存不足整单回滚、写 `inv_movement(type=out)`
- [x] 重复出库双重拦截：状态校验 + `UNIQUE(ref_type, ref_item_id, type)`
- [x] 权限：`so:order` 自己的单、`so:ship` 仓库跨部门出库、`so:report` 日报
- [x] 经营日报：聚合查询（不建表），当日单量/金额/出库/待出库/低库存
- [x] 接口 9 个 + 前端两页（销售订单含日报卡片、待出库）
- [x] 真机验证：浏览器点「出库」→ IT-001 600→590、IT-002 90→85，两张 out 流水

### 3C · 生产工单 + 合伙人 4 tab + 风险扫描 + 智能体任务 + 站内消息（完成，2026-12-01）

出口：工单完工入库，分利可算——**两条全部达成**，证据见文末第七段。

- [x] 建表 9 张（迁移 `0007` / `0008` / `0009`）：`prod_work_order` / `partner_config` /
      `partner_settle_rule` / `partner_performance` / `partner_settle_flow` /
      `biz_risk` / `agent_task` / `agent_exec_log` / `sys_notice`；**23 → 32 张业务表**，升降往返各跑一遍
- [x] 工单状态机 `pending / in_progress / done / cancelled`（英文枚举，不抄参照的中文默认值）
- [x] 完工入库**一次全量**：锁工单 + 锁物料 → 加库存 → 写一条 `inv_movement(type=in)` →
      `UNIQUE(ref_type, ref_item_id, type)` 兜住重复入库（参照的 `stockIn()` 点几次加几次）
- [x] 分权**真生效**：`partner_config` 的 `menu_codes` / `data_scope` 在建立 `Principal` 时并入
      （只放大不缩小），配置保存同步 `sys_user.is_partner`
- [x] 分利规则 `order / performance` 两种模式、比例 + 起算门槛；分权配置与规则都按 (人, 模式) 唯一
- [x] 分利核算**两条触发口**：订单出库后自动按订单核算、业绩台账保存后自动按业绩核算；
      没规则 / 低于门槛 / 不是合伙人 → 不生成流水但**返回跳过原因**
- [x] 幂等靠两个部分唯一索引（`order_id` / `performance_id` 各一条），并发下不会双写
- [x] 结算流水可「确认结算 / 作废」，已结算不能作废
- [x] 风险扫描 5 个来源（库存 / 应付逾期 / 客户未跟进 / 订单停滞 / 工单超期），
      `fingerprint` 唯一去重，处置过的不再翻回，问题消失自动收口
- [x] 智能体任务 4 个模板真实执行：查询与计数全在规则里，模型只写文案，
      输出落 `agent_exec_log` 与 `sys_notice`，**不进任何业务表**
- [x] 定时用 `trigger_type=manual|daily` + `daily_at`（不引 cron 解析器），后台循环每分钟看一眼
- [x] 站内消息：`sys_notice` + 4 个接口 + 顶栏铃铛（列表 / 未读数 / 单条已读 / 全部已读）
- [x] 权限：新增 6 个菜单码（`prod:workorder` / `partner:config` / `partner:rule` /
      `partner:performance` / `partner:settle` / `agent:task`），**19 → 25 个**
- [x] 前端三页：生产工单、合伙人（4 tab 一页）、智能体任务（日志走抽屉）+ 待办中心风险区 + 顶栏铃铛
- [x] 测试新增 **49 条**（工单 11 / 合伙人 16 / 风险 11 / 智能体与消息 11），208 → **257**
- [x] 真机验证：工单完工入库、风险扫描与处置、出库自动分利、确认结算、业绩分利、
      智能体执行、铃铛已读，截图在 `docs/evidence/phase3/{prod,partner,risk,agent,notice}-*.png`

> 与参照的四处**故意不同**：①工单入库不许重复点 ②分权要真进 `Principal`（参照存了不读）
> ③分利幂等靠索引而不是"先查一次" ④风险只有待办中心一个入口，合伙人页不做第五个 tab。
> 理由见 `plan-changes.md` D-016。

## 门槛

- [x] 人工业务链全程无 API 手动调用：建单 → 提交 → 审批 → 收货 → 应付可查 → 付款
- [x] 并发保护可见：同一张单被人先改过之后，后手带旧 version 的操作拿到 **409**、提示是人话、
      抽屉自动刷新到最新版本；并发安全本身由 `get_request(for_update=True)` 的行锁保证
      （代码可指认，**本栈无法用用例复现"真交错"**，理由见 D-017.2）
- [x] 越权可见：无 `purchase:approve` 的账号进不了审批页，也看不到审批按钮
      （临时账号 `reqonly01`：采购菜单下只有「采购申请」，待审批单详情里
      提交 / 取消 / 通过 / 驳回**一个都不出现**）
- [x] `plan.md` §7 3A-1 的验收出口（能问答且能拒答、引用可展开）——证据见文末第四段
- [x] `plan.md` §7 3A-2 的验收出口（公海回收定时任务跑通、客户可认领/释放）——证据见文末第五段
- [x] `plan.md` §7 3B 的验收出口（下单 → 出库 → 库存减 → 可付款）——证据见文末第六段
- [x] `plan.md` §7 3C 的验收出口（工单完工入库、分利可算）——证据见文末第七段

## 证据

### 2026-11-29 · 采购申请与审批（3-前置 第一段）

| 项 | 命令 / 操作 | 结果 |
|---|---|---|
| 类型 / 构建 | `pnpm ts:check`、`pnpm build` | 通过 |
| 新建申请 | 页面建单：宁波恒达 × IT-001 100 个 | 草稿 **PR-20261129-0004**，金额 **35.00**（单价留空 → 取物料采购价 0.3500） |
| 提交 | 详情里点「提交审批」→ 确认 | `approval_status=draft → pending`，`version v0 → v1`，`submitted_at` 落库 |
| 审批列表 | `/purchase/approve`（默认只列待审批） | 出现该单，含理由、金额、来源=人工 |
| 审批 | 填意见「金额小、理由清楚，同意」→ 通过 | `pending → approved`，`version v1 → v2`，审批时间 22:40（截图 `docs/evidence/phase3/approve-flow.png`） |
| 审批留痕 | `select * from pr_approval` | `request_id=4 / attempt_no=1 / step=1 / approve`，**意见原文入库** |
| 待审批清零 | 通过后刷新列表 | 「没有待审批的单」，工作台「提交待审批」计数同步归零 |
| 低权限 | （沿用期二验证）`sales01` 无 `purchase:approve` | 菜单里没有「审批」，详情里也不出现通过/驳回按钮 |

施工中处理的两个实现级问题（记入 `plan-changes.md` D-009）：

1. **列表接口不返回明细行**：`list_requests` 用 `RequestOut` 但没 eager-load `items`，异步下拿不到 →
   列表页去掉「明细」列，改「理由」，明细只在详情里看（不为了列表好看去加 N+1 查询）。
2. **审批意见输入框排在按钮下面**：会让人先点「通过」再找地方写意见 →
   把意见框移进详情组件、放在按钮上方。

### 2026-11-29 · 收货 / 库存 / 应付（3-前置 第二段）

| 项 | 命令 / 操作 | 结果 |
|---|---|---|
| 类型 / 构建 | `pnpm ts:check`、`pnpm build` | 通过 |
| 待收货 | `/inventory/receipts` 第一个 tab | 列出「已通过 + 未收满」的单（当时 2 条），审批时间可见 |
| 整单收货 | 点「整单收货」→ 弹窗列出明细 → 确认 | 生成 **RC-20261129-0003**（来源 #4），待收货从 2 条降到 1 条 |
| 库存联动 | `/inventory/stock` | IT-001 库存 **600 → 700**（+100），低于安全线仍是 IT-002 / IT-003 两个 |
| 流水 | 点 IT-001「看流水」 | 两条 `in`：`500→600`（种子历史单）、`600→700`（本次收货），来源 `pr_receipt_item #3` / `#2` |
| 应付联动 | `/finance/payables` | 新增一条件 **#3 35.00，到期 2026-12-29**（收货日 + 账期 30 天）；逾期仍只有 #1 2275.00 |
| 汇总卡 | 应付页顶部 | 未结清 3 笔 / 4197.00，逾期 1 笔 / 2275.00，逾期行日期标红并挂「逾期」标记 |
| 地址 | `/inventory/stock`、`/inventory/receipts`、`/finance/payables` | 这三个页面**没新增任何后端接口**，全部调已有 API（截图 `stock-flow.png` / `receipts.png` / `payables.png`） |

施工中处理的一个实现级问题：

1. **流水类型的文案对不上**：我先按 `receipt_in` / `receipt_reverse` 写映射，实际后端是
   `in` / `out` / `reverse` / `adjust`（`models/inventory.py` 的 CHECK 约束）→ 改成后端那套，
   并于 `TYPE_LABEL` 里补上 `adjust`。这类地方以 DDL 的 CHECK 约束为准，不要凭印象写。

### 2026-11-29 · 付款（3-前置 第三段，动了后端）

| 项 | 命令 / 操作 | 结果 |
|---|---|---|
| 测试 | `uv run pytest` | **102 passed**（新增 `tests/test_finance_payments.py` 9 条），约 100 秒 |
| lint / 类型 | `ruff check` · `ruff format --check` · `mypy app` | 全过，**82 文件**已格式化、mypy **67 files** strict 无 issue |
| 部分付款 | 应付 #2（1887.00）付 800.00 | `unpaid → partially_paid`，已付 800.00、未付 1087.00；汇总卡未结清从 4162.00 变 3362.00 |
| 付清 | 再付 1087.00 | `partially_paid → paid`，未付 0.00，付款按钮从行里消失；未结清笔数 2 → 1 |
| 付款记录 | 点「记录」 | 一条 `800.00 / 已入账 / 首付 800，测试部分付款`（截图 `payment-dialog.png`） |
| 幂等（HTTP） | 同 key 连发三次 | 3 次都 200，`fin_payment` 只有 **1** 行，`paid_amount` 只加一次；第 2、3 次 `replayed=true` |
| 同 key 不同金额 | 换金额复用 key | 409「幂等键已被另一笔付款占用」，账面不变 |
| 超额 | 未付 25 时付 35.01 | 400「付款金额超过未付余额」，`paid_amount` / `status` / `fin_payment` 行数全不变 |
| 已付后撤销收货 | 付 5.00 再撤销 | 撤销 409，应付保持 `partially_paid`（没被 void） |
| 作废应付 | 先撤销收货再付款 | 409「应付已作废（收货被撤销），不能付款」 |
| 越权 | `sales01` 付款 | 403「缺少功能权限：fin:payable」，且没有产生 `fin_payment` 行 |
| 0 元 / 负数 | `amount=0` | 422（`Field(gt=0)`） |

施工中处理的一个实现级问题（记入 `plan-changes.md` D-010.7）：

1. **状态枚举键名照抄 DDL，别按英文语感写**：我写 `partial`，库里是 `partially_paid`，
   页面上直接把原始状态码显示出来了。和上一段的 `in/out` 是同一类错误。

### 2026-11-30 · KB 知识库（3A-1，整段完成）

| 项 | 命令 / 操作 | 结果 |
|---|---|---|
| 测试 | `uv run pytest` | **168 passed**（知识库新增 **66** 条：provider 20 / 切片 11 / 解析 10 / 入库 6 / 检索 6 / 存储 4 / 接口 5 / 版本 4），约 136 秒 |
| lint / 类型 | `ruff check` · `ruff format --check` · `mypy app` | 全过，mypy **78 files** strict 无 issue |
| 迁移 | `alembic upgrade head` → `downgrade -1` → `upgrade head` | 三次都成功，`0004` 可回滚 |
| 召回质量 | 探针 `scripts/probe_kb_retrieval.py`（297 块 / 20 题） | `recall@1` 8/15、**`recall@5` 15/15**；精排后 Top-1 命中 10/15 |
| 拒答判据 | 同上 | 可答题精排分 **0.876–0.999**，不可答题 **≤0.087** → 阈值定 **0.5** |
| 真机入库 | 六篇种子语料（约 7 500 字） | 切 **42 块**，全部 `vector_status=1`；首篇 46 s（含模型加载），其余 4–7 s |
| 真机问答 | 5 个问题（3 可答 / 2 不可答） | **5/5 判定正确**：可答 top 0.978 / 0.997 / 0.978，不可答 0.0001 / 0.0000 |
| 版本恢复 | 改一句重传 → 打开抽屉 → 点回滚 | v2 生成、v1 退位；回滚后列表回到 v1，问答不再命中 v2 那句 |
| 降级链 | `EAW_EMBED_PROVIDER=off` | 退字符二元组关键词检索，页面标 `no_provider`，不报错 |
| 2C2G 实测 | 服务器上 int8 ONNX（见 `candidates.md`） | 向量化 270 MB / 63 ms **可行**；精排 758 MB / 2.9 s **不可行** → prod 精排走 API |

施工中在浏览器里点出来的五个显示问题（都已修）：标题取了文件名、切片正文露出 `**`、
章节路径重复文档标题、低于阈值的候选混进「依据」、抽屉里的正文没剥 markdown。

### 2026-11-30 · CRM（3A-2，整段完成）

| 项 | 命令 / 操作 | 结果 |
|---|---|---|
| 测试 | `uv run pytest` | **196 passed**（CRM 新增 **16** 条），约 149 秒 |
| lint / 类型 | `ruff check` · `mypy app` | 全过，mypy **84 files** strict 无 issue |
| 前端 | `pnpm ts:check` · `pnpm build` · `eslint src/views/Crm` | 全过 |
| 迁移 | `alembic upgrade head` → `downgrade 0004` → `upgrade head` | 三次都成功，`crm%` 表 3 → 0 → 3 |
| 建表 | `pg_tables like 'crm%'` | `crm_customer` / `crm_follow` / `crm_daily_report`，19 张表变 **22** 张 |
| 种子 | `python -m app.seed` | 4 个客户：2 私海（sales01）+ 2 公海；其中一个 40 天没跟进 |
| 认领 | 公海页点「认领」陈国强 | 公海从 2 条降到 1 条，客户变成自己名下（截图 `crm-claim.png`） |
| 先到先得 | 用例 `test_claim_is_first_come_first_served` | A 认领 `(1, 0)`；B 再认领同一客户 `(0, 1)`，不报错 |
| 回收 | 公海页点「跑一次回收」 | 李娜（40 天没跟进）回到公海，张伟（2 天前跟过）不动 → 公海 2 条（截图 `crm-recycle.png`） |
| 锁 | 用例 `test_recycle_skips_when_lock_is_held` | 另一个会话持有 advisory lock 时返回 `-1`（跳过），不重复回收 |
| 跟进 | 客户详情里记录一次电话跟进 | `crm_follow` 落库，客户「最近跟进」由 11/28 变 11/30 22:54（服务器写） |
| 日报 | 日报页填 12 个电话 + 心得 → 保存 | 状态从「还没写」变「已填写」，再进入值仍在（截图 `crm-daily-saved.png`） |
| 越权 | 用例 `test_api_rejects_user_without_crm_menu` | `buyer01`（无 crm 码）调 `/crm/customers` → **403** |

施工中处理的两个实现级问题：

1. **`apply_scope` 默认找 `owner_id`，CRM 表列名是 `owner_user_id`**：第一次跑测试直接
   `ValueError: CrmCustomer 没有字段 owner_id`。数据权限收口会**显式报错而不是静默放行**，
   这一点是对的，但调用方必须传 `owner_field`——`services/crm.py` 里三处都已传。
2. **给销售角色加菜单码会把已有用例打翻**：我顺手把 `kb:ask` 也给了销售，结果
   `test_user_without_menu_is_forbidden` 从 403 变 200。销售不需要知识库问答，
   已回退成只给 4 个 `crm:*` 码——**改种子数据前先看一眼哪些用例依赖它**。

### 2026-11-30 · 销售订单与出库（3B，整段完成）

| 项 | 命令 / 操作 | 结果 |
|---|---|---|
| 测试 | `uv run pytest` | **208 passed**（销售新增 **11** 条 + 时区回归 1 条），约 176 秒 |
| lint / 类型 | `ruff check .` · `ruff format --check .` · `mypy app` | 全过，mypy **88 files** strict 无 issue |
| 前端 | `pnpm ts:check` · `pnpm build` · `eslint src/views/Sales` | 全过 |
| 迁移 | `alembic upgrade head`（0005 → 0006） | 成功；`so%` 表 2 张 + 序列 `seq_so_order_no` |
| 种子单 | `python -m app.seed` | **SO-20261130-0001** 张伟 2157.00，IT-001 ×10 + IT-002 ×5，状态 `confirmed` |
| 销售页 | `/sales/orders` | 日报卡片（今日订单 1 / 下单 2157.00 / 出库 0 / 待出库 1 / 低库存 2）+ 列表 1 条，截图 `so-orders.png` |
| 出库 | `/sales/shipping` 点「出库」→ 确定 | 提示"出库完成，写入 2 条库存流水"，列表清空（截图 `so-ship.png`） |
| 库存联动 | `select stock_num from md_item` | IT-001 **600 → 590**、IT-002 **90 → 85** |
| 流水 | `select * from inv_movement where ref_type='so_order_item'` | 两条 `out`：`10 / 600→590`、`5 / 90→85`，`ref_id` 指向订单 |
| 订单状态 | `select status, shipped_at from so_order` | `shipped`，`shipped_at` 已写 |
| 失败分支 | 用例 `test_insufficient_stock_keeps_everything` | 库存不足时库存不变、订单仍 `confirmed`、一条流水都没写 |
| 重复出库 | 用例 `test_ship_twice_is_rejected` | 第二次 409 |
| 跨部门 | 用例 `test_warehouse_can_ship_other_department_order` | 仓管（仓储部）能出销售部的单；但他自己的订单列表是 0 条 |
| 越权 | `test_api_rejects_user_without_so_menu` | `buyer01` → **403** |

施工中处理的问题：

1. **`next_no()` 的 `DocKind` 是 Literal**，加 `so` 时只加了 `_SEQUENCES` 没加类型 → mypy 报错。
   这类"两处要同时改"的地方，mypy 是唯一能兜住的。
2. **`app.seed` 不是重置脚本**：跑完 pytest 后残留的订单/库存不会被种子修掉，反而因为
   `_seed_sales_order` 见"已有订单"就跳过，留下测试数据。重灌前必须显式 TRUNCATE
   （23 张表 + 4 个序列），这一点已记进 `AGENTS.md` §5 #13。**后续补了脚本**，见 D-015。
3. **经营日报的"当天"算错了时区**（2026-12-01 凌晨跑测试时暴露）：我把业务日的 00:00 当成
   **UTC** 零点，而 plan §3.3 要求按 `Asia/Shanghai`。结果凌晨 0–8 点下的单（UTC 还在前一天）
   被算进前一天，`orders` 统计成 0。修法：用配置时区构造当天 00:00 再 `astimezone(UTC)`，
   并补一条纯函数回归用例 `test_day_bounds_follow_business_timezone`（断言 12-01 的窗口
   是 `11-30T16:00Z → 12-01T16:00Z`）。**这类 bug 只在特定时段出现，必须用固定入参测，不能靠跑一遍。**

### 2026-12-01 · 生产工单 / 合伙人 / 风险 / 智能体 / 站内消息（3C，整段完成）

| 项 | 命令 / 操作 | 结果 |
|---|---|---|
| 测试 | `uv run pytest` | **257 passed**（新增 49 条），约 261 秒 |
| lint / 类型 | `ruff check .` · `ruff format --check .` · `mypy app` | 全过，mypy **109 files** strict 无 issue |
| 前端 | `pnpm ts:check` · `pnpm build` · `eslint` | 全过 |
| 迁移 | `upgrade head` → `downgrade 0006` → `upgrade head` | 三遍都成功；`pg_tables` **24 → 33 → 24 → 33** 行（23 → 32 张业务表 + `alembic_version`） |
| 重置脚本 | `scripts/reset_demo.py --yes` | 「已清空 32 张表、重置 5 个序列」，表清单自动跟上了新表 |
| 种子 | `python -m app.seed` | 工单 `WO-20261201-0001`（IT-005 ×5，待排产）/ `sales01` 合伙人配置 + 2 条分利规则 / 2 个智能体任务 |
| 完工入库 | `/prod/work-orders` 点「完工入库」→ 填 5 → 确定 | 工单 `WO-20261201-0001` 状态 → **已完工**、已入库 5；`md_item` IT-005 库存 **12 → 17**；`inv_movement` 一条 `in / 5 / 12→17 / ref=prod_work_order#1`；站内消息 1 条给仓管（截图 `prod-work-orders.png` / `prod-complete.png`） |
| 重复入库 | 用例 `test_complete_twice_is_rejected_and_stock_unchanged` | 第二次 409，**库存一个数都不变**（参照的 `stockIn()` 在这里会加两次） |
| 风险扫描 | 待办中心点「跑一次扫描」 | 4 条：2 个低库存 + 应付 #1 逾期 5 天 + 客户「宁波海翔」40 天未跟进；顶部「待处置风险」4（截图 `risk-workbench.png`） |
| 风险处置 | 点一条「处置」 | 待处置 4 → **3**，该条 `status=handled`、`handled_by=admin` |
| 分利（订单） | 仓管出库 `SO-20261201-0001` | 库存 IT-001 **600 → 590**、IT-002 **90 → 85**；同时自动生成结算流水：基数 **2157.00** × 5% = **107.85**，`pending`，来源写「订单 … 出库后自动核算」 |
| 分利（业绩） | 合伙人 · 业绩 · 登记 1000.00 | 台账 `ratio=10.00` / `estimate=100.00`（与流水金额一致），生成第二条流水 `performance` **100.00** |
| 结算确认 | 合伙人 · 结算 点「确认结算」 | 流水 → `settled`；汇总从「待结算 107.85 / 已结算 0.00」变成「**待结算 0.00 / 已结算 107.85**」（截图 `partner-settle.png`） |
| 分权生效 | 用例 `test_partner_config_actually_grants_menu` | 只有 `workbench:todo` 的账号访问 `/inv/low-stock` **403**；给一条 `partner_config(menu_codes=['inv:stock'])` 后同一 cookie 再请求 **200**；停用后回到 403 |
| 智能体 | `/agent/tasks` 点「立即执行」 | 日志 `success / manual / rule / no_endpoint`，输出「风险巡检完成：本轮扫到 4 条风险，新增 0 条，已存在 4 条，自动收口 0 条」+ 未处置清单（截图 `agent-logs.png`） |
| 站内消息 | 顶栏铃铛 | 红点 1，展开看到「风险预警 / 每日经营风险巡检 / …」，点一下变已读（截图 `notice-bell.png`） |
| 越权 | 用例 `test_api_rejects_user_without_prod_menu` / `…_risk_…` / `…_agent_…` | `sales01` → 403、无 `workbench:todo` 的账号 → 403、`wh01` → 403 |

施工中在浏览器里点出来的四个问题（都已修）：

1. **`page_size=200` 打 422**：后端列表都有 `Query(le=100)`，前端传 200 直接 422。
   更糟的是它把 `onMounted` 里的 `await loadItems()` 打崩，**整页列表跟着空白**——
   看起来像"工单没建成功"，其实是下拉的数据源先失败。改：传 100，且 `onMounted` 用
   `Promise.allSettled`（主内容不该被一个次要下拉拖死）。同一处 bug 在 `/org/users` 上也犯了一次。
2. **铃铛展开显示「暂时没有消息」**：`@update:visible` 在受控 `visible` + 外层 div 点击的组合下
   根本不触发，列表请求一次都没发出（后端日志里没有 `/notice/list`）。改成 `watch(open)`。
3. **智能体定时判断的时区**（见 `plan-changes.md` D-016.16）：`last_run_at` 是 UTC，
   和业务时区的 `now` 直接比 `.date()` → 早上跑完当天还会重复触发。
4. **文案里的 `**` 原样显示**：`ElMessageBox` 和普通 HTML 都不认 markdown 加粗，
   「且\*\*只能入库一次\*\*」会带着星号出现在对话框里。去掉星号。

> 这一段的四个问题里有三个是**同一个病根**：只跑编译和测试，不打开浏览器看。
> 页码上限（422）、组件事件不触发（空白面板）、markdown 当富文本用（多余字符），
> 测试和 `ts:check` 全都拦不住——它们只在真实点击时才现形（AGENTS §6 #5）。

### 2026-12-01 · 门槛尾巴：并发 409 与越权（补期三最后两条）

| 项 | 命令 / 操作 | 结果 |
|---|---|---|
| 测试 | `uv run pytest` | **258 passed**（新增 `test_two_sessions_submit_same_version_only_one_takes_effect`），约 273 秒 |
| 变异实验 | 临时摘掉 `get_request()` 的 `with_for_update()` 再跑那条新用例 | **仍然通过** → 它证明不了"真并发"，只能当结果不变量哨兵；已回滚并如实写进 docstring |
| 接口 409 | 带旧 version 重复提交 | `HTTP 409 {"code":"CONFLICT","message":"只有草稿可以提交审批；被驳回的单据请先「退回草稿」"}` —— 人话，不是原始码 |
| 页面 409 | 抽屉停在 v0/草稿，外部先把单子提交掉，再点「提交审批」 | 服务端 409；抽屉**自动刷新**到 v1/待审批（`refreshDetail()` 在 catch 里）。截图 `conflict-409.png` |
| 越权（菜单） | `reqonly01`（只有 `workbench:todo` + `purchase:request`）登录 | 采购菜单下**只有「采购申请」，没有「审批」**；也没有「库存」。截图 `rbac-no-approve-menu.png` |
| 越权（按钮） | 同一账号打开 **待审批** 单 `PR-20261201-0008` | 提交 / 取消 / 审批通过 / 驳回**一个都不出现**，连操作区的 version 提示也没有。截图 `rbac-no-approve-buttons.png` |
| 账号来源 | `.scratch/make_reqonly.py`（走 `/org/roles` + `/org/users`） | 种子四个账号都不符合条件：`sales01` 没有 `purchase:request`，`buyer01` 两个码都有 |

施工中确认的三件事（都不是 bug，但改变了这条门槛的写法）：

1. **"两人同时"在本栈上验不出真交错**：`FOR UPDATE` 把第二个事务串行化，而本地库提交比两条请求的交叠窗口快，第二个读到的已是 `pending`。顺序请求与真并发得到的结果一模一样（见 D-017.2）。
2. **版本冲突那句文案在 UI 上不可达**：`updateRequestApi` 全项目没被调用过（没有「编辑草稿」入口），而所有 UI 动作都同时改状态、状态检查在前，所以拿到的永远是「只有草稿可以提交审批」。两句都是 409、都成立，不改（D-017.3）。
3. **无 `md:item` / `md:supplier` 的账号，采购详情里供应商与物料显示成 `#1`**：`loadLookups()` 403 被 `allSettled` 吞掉，地址还在、内容降级。既有问题，非本期引入（D-017.4）。

> 唯一没做到的是**给 409 的 Toast 截图**：`ElMessage` 3 秒自动消失，而工具每次往返更久，
> 三次尝试（含"只点一次 + 立刻截屏"）都没抢到。改用 409 响应体原文 + 抽屉自动刷新的截图
> 作为证据，并把这件事写进 D-017.5，不假装截到了。



