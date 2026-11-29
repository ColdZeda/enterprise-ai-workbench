# 企业 AI 工作台（AI-ERP）

> 让 AI 在真实业务单据上「查得到、算得准、改得动、改错能退」。
> 不是"给 ERP 加 AI 功能"，是"**给 AI 加业务约束**"。

> 🚧 **状态：期一（人工业务链）已完成并封口，期二（采购补货 AI）进行中。** 当前进度见 `STATUS.md`。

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

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.12 · FastAPI · SQLAlchemy 2.0（异步）· Alembic |
| 数据库 | PostgreSQL 16 · pgvector |
| 前端 | Vue 3.5 · Vite 6 · Element Plus · Pinia · ECharts |
| 认证 | PyJWT · httpOnly cookie · CSRF |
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
```

演示账号：`admin` / `buyer01` / `sales01` / `wh01`，口令 `Eaw@2026demo`。
接口文档在 <http://127.0.0.1:8000/docs>。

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
