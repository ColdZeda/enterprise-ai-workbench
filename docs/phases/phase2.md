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
- [ ] 场景枚举 + 规则降级（`provider=real|rule` + `fallback_reason`）
- [ ] 超时、失败、无 key 三条降级路径都写 `ai_action`
- [ ] **LLM 调用不进事务**

### 工具（5–6 个，无 write / 无 delete / 无 approve）
- [ ] `query_stock` / `query_supplier` / `query_price_history` / `query_pending_requests`（read）
- [ ] `draft_purchase_request` / `revise_draft`（draft）
- [ ] 服务端 registry：input schema + 所需权限 + 数据域 + 审计字段
- [ ] ToolPolicy：`read` / `draft` 可用，`write` 直接 `raise`
- [ ] function calling 循环（最多 6 轮、总超时 30s、token 预算上限）

### 草稿与确认
- [ ] `ai_draft`：`version / expires_at / source_snapshot / base_entity_version / status`
- [ ] diff（字段级：before / after / inferred 标记）
- [ ] basis（引用来源：库存记录、历史价）
- [ ] 确认协议：只收 `draft_id + version + idempotency_key`；冲突 **409**
- [ ] 依据变化 → 标 `stale`，要求重新生成
- [ ] 确认时重验：用户状态、功能权限、数据范围
- [ ] 生成的 PR 带唯一 `source_draft_id`

### 界面
- [ ] 待审草稿箱
- [ ] AI 动作详情（工具链 + diff + 依据）
- [ ] 全局助手浮层
- [ ] 无 key 时浮层切成「建议卡 + 表单」，**演示动线不变**

## 门槛（全部满足才算完成）

- [ ] 一句话 → 查库存 → 查历史价 → 生成草稿 → 草稿箱出现 → 看 diff → 确认落库
- [ ] 驳回后草稿不可再确认；过期后返回明确错误
- [ ] 同一草稿重复确认只生成一张 PR（幂等键 + 唯一约束）
- [ ] 版本冲突返回 409，不静默覆盖
- [ ] 依据变化（库存/价格被改）后确认被拒，标记 `stale`
- [ ] 低权限用户请求建单被拒，且记入 `ai_action`
- [ ] 无 key（删掉配置）仍能走完：建议卡 → 生成草稿 → 人审 → 落库
- [ ] 有测试证明 LLM 调用发生在事务之外

## 证据

（完成后追加）
