# phase2 — 采购补货 AI

> 对应 `docs/plan.md` §7「期二」。阶段结束封口。
> **本期结束即形成「可展示作品」——不等到期五。**

## 承接期一（封口后补记）

期一文件已封口不再追加，后续这些事实记在这里：

| 日期 | 事项 | 结果 |
|---|---|---|
| 2026-11-29 | 远程仓库建立 | <https://github.com/ColdZeda/enterprise-ai-workbench>（public，`main` 已推送） |
| 2026-11-29 | CI 首次在 GitHub 实跑（run #1） | **success**：ruff → ruff format → mypy → `upgrade head` → `downgrade base` → `upgrade head` → pytest（65 passed），全程用 `pgvector/pgvector:pg16` service 容器 |

> 这一条补上了 `phase1.md` 门槛里"迁移升降**在 CI** 通过"的最后一环——之前只是本地验过，
> 现在 CI job 真的跑绿了。

## 目标

证明一件事：**AI 能真正下手改业务数据，但每一下都在笼子里。**
所有产出落 `ai_draft`；人点确认才生成采购申请草稿；提交审批仍走人工 API。

## 开工动作

1. 读 `AGENTS.md` §1「AI 层红线」（8–12 条）、`docs/plan.md` §5。
2. 先写 `ai_action` / `ai_draft` 的写入纪律（同一服务写入，禁止各处自行更新）。
3. 先写失败路径的测试，再写成功路径。

## 任务

### 网关
- [ ] `gateway.complete(scene, prompt, payload)` 单一出口
- [x] 场景枚举 + 规则降级（`provider=real|rule` + `fallback_reason`）
- [x] 超时、失败、无 key 三条降级路径都写 `ai_action`
- [x] **LLM 调用不进事务**

### 工具（5–6 个，无 write / 无 delete / 无 approve）
- [x] `query_stock` / `query_supplier` / `query_price_history` / `query_pending_requests`（read）
- [x] `draft_purchase_request` / `revise_draft`（draft）
- [x] 服务端 registry：input schema + 所需权限 + 数据域 + 审计字段
- [x] ToolPolicy：`read` / `draft` 可用，`write` 直接 `raise`
- [x] function calling 循环（最多 6 轮、总超时 30s、token 预算上限）

### 草稿与确认
- [x] `ai_draft`：`version / expires_at / source_snapshot / base_entity_version / status`
- [x] diff（字段级：before / after / inferred 标记）
- [x] basis（引用来源：库存记录、历史价）
- [x] 确认协议：只收 `draft_id + version + idempotency_key`；冲突 **409**
- [x] 依据变化 → 标 `stale`，要求重新生成
- [x] 确认时重验：用户状态、功能权限、数据范围
- [x] 生成的 PR 带唯一 `source_draft_id`

### 界面
- [ ] 待审草稿箱
- [ ] AI 动作详情（工具链 + diff + 依据）
- [ ] 全局助手浮层
- [ ] 无 key 时浮层切成「建议卡 + 表单」，**演示动线不变**

## 门槛（全部满足才算完成）

- [x] 一句话 → 查库存 → 查历史价 → 生成草稿 → 草稿箱出现 → 看 diff → 确认落库
- [x] 驳回后草稿不可再确认；过期后返回明确错误
- [x] 同一草稿重复确认只生成一张 PR（幂等键 + 唯一约束）
- [x] 版本冲突返回 409，不静默覆盖
- [x] 依据变化（库存/价格被改）后确认被拒，标记 `stale`
- [x] 低权限用户请求建单被拒，且记入 `ai_action`
- [ ] 无 key（删掉配置）仍能走完：建议卡 → 生成草稿 → 人审 → 落库
- [x] 有测试证明 LLM 调用发生在事务之外

> 最后一条只差前端那一环：**后端动线已通**（无 key 时 `suggest → confirm` 全程不依赖模型），
> 但 plan 要求的是"浮层切成建议卡 + 表单"，那要等界面做完才算数。

## 证据

（完成后追加）

### 2026-11-29 · 网关 + 只读工具 + 台账

| 项 | 命令 / 操作 | 结果 |
|---|---|---|
| 测试 | `uv run pytest` | **79 passed**（新增 `test_ai_assistant.py` 14 条；耗时 80s，主要是每个用例重灌种子时的 bcrypt 开销） |
| lint / 类型 | `ruff check` · `ruff format --check` · `mypy app` | 全过，mypy **63 files** strict 无 issue |
| 降级路径 | 分别注入 timeout / HTTP 500 / 非法返回体 / 无端点 | 四种都返回 `provider=rule` + 对应 `fallback_reason`（`timeout` / `http_500` / `bad_response` / `no_endpoint`），**没有一个向上抛异常** |
| 意图识别（真实 HTTP） | 5 个问题打 `/assistant/ask` | `query_stock` / `query_price_history` / `query_pending_requests` / `query_supplier` 各自命中；"这个多少钱"没有物料编码 → 返回帮助文本，**不瞎猜** |
| 台账 | `/assistant/actions` | 7 条，全部 `policy=read`、`provider=rule`、`reason=no_endpoint`、`execution_status=succeeded`、`review_status=not_required` |
| 工具过滤 | `sales01`（只有 `workbench:todo`）提问 | 一个工具都拿不到，只回帮助文本，不泄露数据 |
| write 档 | `assert_policy_allowed(WRITE)` / `registry.register(...)` | 两处都抛 `WritePolicyForbidden`；`registry.all_tools()` 里不存在 write 档 |
| **LLM 不在事务内** | `test_llm_call_holds_no_db_transaction` | 在模型调用那一刻查 `pg_stat_activity`，本应用 `idle in transaction` 连接数 **= 0** |

施工中发现并处理的问题（记入 `plan-changes.md` D-006）：

1. **规则引擎会"猜"**：`"采购价多少"` 里没有物料编码时，原实现会随手拿一个物料的价格回，
   等于编数据 → 改为「没有具体物料就说不懂」。
2. **PowerShell 发中文 body 会按 ANSI 编码**，服务端收到乱码后走兜底，
   冒烟结果全是同一个工具 → 冒烟脚本改用 Python/httpx（与 pytest 同一栈）。
3. `llm_base_url` 是 `str | None`，`llm_configured` 这个 property 不能给 mypy 收窄
   → 在网关里显式落到局部变量并断言非空。

### 2026-11-29 · 草稿与确认协议

| 项 | 命令 / 操作 | 结果 |
|---|---|---|
| 测试 | `uv run pytest` | **93 passed**（新增 `test_ai_drafts.py` 14 条） |
| lint / 类型 | `ruff check` · `ruff format --check` · `mypy app` | 全过，mypy **65 files** strict 无 issue |
| 工具清单 | `registry.all_tools()` | 6 个：4 × `read` + 2 × `draft`（`draft_purchase_request` / `revise_draft`），**无 write** |
| 生成草稿 | `POST /assistant/drafts/suggest`（IT-002 × 20） | 草稿 `pending` v0，金额 4300.00；依据 3 条（库存/价格/供应商）；**`pr_request` 行数不变**（不碰业务表） |
| 确认 | `POST /assistant/drafts/{id}/confirm` | 生成 `PR-…` 且 `approval_status=draft`、`source_draft_id` 可溯源；**不提交审批** |
| 重复确认 | 同一草稿连点两次 | 两次都 200，且**同一个 `request_id`**；库里只有 1 张单 |
| 客户端塞 payload | body 里加 `payload/total_amount` | 被完全忽略，落库金额仍 4300.00 |
| 篡改草稿金额 | 直接改库里 payload 的 amount/total | 确认后落库仍 4300.00（按 qty × unit_price 重算） |
| 版本冲突 | `version=99` | 409，消息含"版本" |
| 依据变化 | 生成后把 IT-002 库存改成 1 | 409「依据已变化…」，草稿标 `stale`，再确认仍 409 |
| 过期 | 把 `expires_at` 改到过去 | 409「草稿已过期」，草稿标 `expired` |
| 驳回 | `POST …/reject` | 草稿 `rejected`，再确认 409 |
| 越权（他人草稿） | 销售被临时授予 `purchase:request` 后确认别人的草稿 | 403「只能操作自己生成的草稿」 |
| 越权（无权限建单） | 销售请求建草稿 | 403，**且台账多一条 `execution_status=failed` 的 `ai_action`** |
| 修订 | `revise_draft` 把数量改 20→30 | version → 1，返回字段级 diff（`items[IT-002].qty` changed），详情里能查到这次变更 |

施工中处理掉的两个实现级问题（记入 `plan-changes.md` D-006.10 / D-006.11）：

1. **`Decimal` 进 JSONB 直接炸**：报错落在 `json/encoder.py`，离现场很远。
   → 台账写入前统一 `jsonable()` 洗一遍。
2. **`Mapped[dict[str, object]]` 让 mypy 把 payload 推成 `object`**，后续迭代全报错。
   → 改 `dict[str, Any]`，只改类型标注、不动 DDL。
