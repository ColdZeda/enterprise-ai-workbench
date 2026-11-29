# 企业 AI 工作台（AI-ERP）

[![CI](https://github.com/ColdZeda/enterprise-ai-workbench/actions/workflows/ci.yml/badge.svg)](https://github.com/ColdZeda/enterprise-ai-workbench/actions/workflows/ci.yml)

> 让 AI 在真实业务单据上「查得到、算得准、改得动、改错能退」。
> 不是"给 ERP 加 AI 功能"，是"**给 AI 加业务约束**"。

> 🚧 **状态：期一（人工业务链）已封口；期二（采购补货 AI）后端完成，前端进行中。**
> 当前进度见 `STATUS.md`。

## 它解决什么问题

企业里的 AI 通常停在这两种形态：聊天框（问一句答一句）、或者生成一段文字贴进系统。

这个项目要回答的问题是：**AI 能不能直接下手改业务单据，并且每一下都可控？**

## 核心设计

| 设计 | 做法 |
|---|---|
| **AI 不直写业务表** | 所有 AI 产出落 `ai_draft`，人点确认才生成业务单据 |
| **AI 不删除、不审批** | 审批、收货、付款只能由人工业务 API 执行 |
| **工具策略在服务端** | 三档 `read / draft / write`，`write` 档代码里直接拒绝 |
| **每一次动作留痕** | `ai_action` 台账：意图、工具、参数、模型、token、耗时、是否人审 |
| **依据可展开** | 每条草稿带引用来源与字段级 diff |
| **改错能退** | 未付款收货可整单撤销（反向流水 + 应付冲销）；付款后只走审计与贷记 |
| **无 key 不塌** | 模型不可用时降级为确定性规则，演示动线不变 |

## 业务范围

P0 只做一条链，把它做透：

```
采购申请 → 单级审批 → 整单收货 → 库存 → 应付
```

销售、生产、合伙人、知识库在后续期扩展。完整范围见 `docs/plan.md` §1。

## AI 现在能做什么（已实现）

| 能力 | 说明 |
|---|---|
| 查库存 / 查供应商 / 查历史采购价 / 查在途申请 | 4 个只读工具，受菜单码与数据范围限制 |
| 生成采购草稿 | 2 个 `draft` 档工具，**只写 `ai_draft`，不碰业务表** |
| 字段级 diff + 依据 | 每条建议都能点回具体表与字段（库存记录、采购价、供应商账期） |
| 人审确认 | 客户端只提交 `draft_id + version + idempotency_key`；金额服务端重算 |
| 依据过期检测 | 生成后库存/价格变了，确认会被拒并标 `stale` |
| 动作台账 | 每次调用记 `ai_action`：工具、参数、模型、token、耗时、是否人审 |
| 无 key 降级 | 四类失败（无端点/超时/HTTP 错误/返回体异常）都降级为确定性规则，**且在回复里显式标注** |

**AI 没有任何写权限**：无 `write` 档、无删除、无审批。审批、收货、付款只能由人工 API 执行。

界面上这条链是可见的：全局助手浮层 → 问一句 → 若模型不可用自动切成**建议卡 + 表单** →
生成草稿 → 待审草稿箱看依据与字段级 diff → 人点确认 → 变成采购申请（仍需人工提交审批）。

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.12 · FastAPI · SQLAlchemy 2.0（异步）· Alembic |
| 数据库 | PostgreSQL 16 · pgvector |
| 前端 | Vue 3.5 · Vite 6 · Element Plus · Pinia · ECharts（模板基线 `vue-element-plus-admin` v2.10.0） |
| 认证 | PyJWT · httpOnly cookie · CSRF 双重提交 |
| 部署 | Docker Compose（3 容器：api / pg / nginx） |

## 本地跑起来

```powershell
# 1) 数据库（需要 Docker Desktop 已启动）
cd deploy; copy .env.example .env; docker compose up -d db

# 2) 后端
cd ..\backend; copy .env.example .env
uv sync
uv run alembic upgrade head
uv run python -m app.seed            # 演示数据（含 2 个低库存物料、1 张逾期应付）
uv run uvicorn app.main:app --reload --port 8000

# 3) 前端（另开一个终端）
cd ..\frontend
pnpm install
pnpm dev                             # http://127.0.0.1:4000 ，/api 已代理到 8000
```

演示账号：`admin` / `buyer01` / `sales01` / `wh01`，口令 `Eaw@2026demo`。
接口文档在 <http://127.0.0.1:8000/docs>，前端在 <http://127.0.0.1:4000>。

> 想验证「无 key 也能走完」：不配 `EAW_LLM_BASE_URL` / `EAW_LLM_API_KEY` 就是那个状态，
> 助手会标注 `规则降级·no_endpoint`，并按建议卡的路子继续。

## 推送与镜像

推送需要你自己的 GitHub 凭据，**不要把它写进仓库或聊天**。两种都行：

```powershell
# A. gh CLI 登录一次，之后 git push 自动带凭据
gh auth login

# B. 用系统凭据管理器（首次 push 时弹窗输入 PAT，之后自动记住）
git remote add origin https://github.com/<你的账号>/enterprise-ai-workbench.git
git push -u origin main
```

Gitee 镜像（国内访问）：

```powershell
git remote add gitee https://gitee.com/<你的账号>/enterprise-ai-workbench.git
git push gitee main
```

## 文档

| 想看什么 | 去哪 |
|---|---|
| 施工基线（做什么、什么顺序、什么门槛） | `docs/plan.md` |
| 改动记录（为什么改、怎么还原） | `docs/plan-changes.md` |
| 未定想法 | `docs/candidates.md` |
| 各期记录 | `docs/phases/` |
| 当前进度 | `STATUS.md` |
| 协作约束 | `AGENTS.md` |

## 许可证

待定。
