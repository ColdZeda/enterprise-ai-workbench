# 企业 AI 工作台

采购申请 → 审批 → 收货 → 库存 → 应付 → 付款，一套能真跑起来的 ERP 演示系统，
上面盖一层受约束的 AI 助手：**AI 只出草稿，落库、审批、收货、付款都由人点。**

在线演示 <http://120.24.67.82:8080>　四个演示账号 **`admin` / `buyer01` / `sales01` / `wh01`**，口令均为 `testtest`。
（分别是管理员 / 采购 / 销售 / 仓管，用来看同一份数据在不同权限下的样子；手机号与邮箱见下方表格）

![工作台](docs/evidence/readme/workbench.png)

## 这是什么

模型能查库存、查历史价、查供应商账期，给出"铝板 2mm 建议补 10 个"这样的草稿；
它不能建单、不能改数据、不能审批。人看过依据、点确认，采购申请才真的落地。

这条边界写在代码里，不是写在文档里：`app/ai/policy.py` 的 `write` 档在注册表层面直接抛异常，
确认接口只收 `draft_id + version + idempotency_key`（金额和明细由后端重算），
每笔 AI 动作——工具、参数、耗时、降级原因——都记在 `ai_action`。

业务不止采购：客户与公海、销售出库、生产工单、合伙人分利、风险台账、知识库问答、消息中心、批量导入导出。

## 界面

**AI 草稿箱** —— 每条建议带依据，能点回 `md_item#2.purchase_price` 这样的具体字段。

![AI 草稿](docs/evidence/readme/ai-draft.png)

**采购审批** —— 通过后单据版本 v1 → v2，审批人、时间、意见单独落表，老单不回改。

![采购审批](docs/evidence/readme/purchase.png)

**知识库问答** —— 先召回再精排，命中分数低于 0.5 就明确拒答；回答下面挂着引用和分数。

![知识库问答](docs/evidence/readme/kb-ask.png)

**模型接入** —— 对话 / 向量 / 精排三组端点与密钥，加密存库、页面只回显尾四位。
留空跟随 `.env`，填了就覆盖 `.env`。

![模型接入](docs/evidence/readme/settings.png)

**组织管理** —— 员工 / 部门 / 角色三页，数据范围（全企业 / 本部门 / 仅本人）跟着角色走。

![组织管理](docs/evidence/readme/org.png)

## 架构

三个容器，nginx 同源反代，省掉 CORS 与 Cookie 跨域：

```mermaid
graph LR
  B["浏览器<br/>Vue 3 + Element Plus"] -->|"80"| W["web<br/>nginx + 静态包"]
  W -->|"/api 反代"| A["api<br/>FastAPI + Uvicorn"]
  A -->|"SQL"| D[("PostgreSQL 16<br/>+ pgvector")]
  A -.->|"可选，local / remote / off"| M["模型服务<br/>百炼 / DeepSeek"]
```

AI 问一句发生了什么：

```mermaid
sequenceDiagram
  autonumber
  participant U as 用户
  participant A as API
  participant DB as 数据库
  participant G as 模型网关
  U->>A: 问「IT-001 该补多少」
  A->>DB: 查库存、历史价、在途（只读工具）
  A-->>A: 先结束读事务
  A->>G: 带着工具结果请求模型
  G-->>A: 意图 + 建议参数
  A->>DB: 落 ai_draft（业务表一行不动）
  U->>A: 点确认，只提交 draft_id + version + 幂等键
  A->>DB: 重算金额、重验权限 → 生成采购申请
```

后端分层：`app/api/v1`（路由、菜单码、数据范围）→ `app/services`（业务规则与事务）→
`app/models`；AI 在 `app/ai/` 里单独一层，只通过工具拿数据。

## 跑起来

**整栈（三容器）**

```bash
git clone https://github.com/ColdZeda/enterprise-ai-workbench.git && cd enterprise-ai-workbench
bash deploy/bootstrap.sh          # 生成 .env（随机口令与密钥）→ 起 db / api / web
# 要演示数据时（会清库）
docker compose -f deploy/docker-compose.yml exec api python scripts/reset_demo.py --yes --force
docker compose -f deploy/docker-compose.yml exec api python scripts/kb_reseed.py
```

打开 `http://<IP>:8080`，用 `admin` / `testtest` 登录；`bash deploy/smoke.sh` 自检容器、静态页、API、登录与内存。

演示账号（四个账号口令均为 `testtest`，登录页有一键填充）：

| 账号 | 角色 | 手机号 | 邮箱 |
|---|---|---|---|
| `admin` | 管理员 | 13800000001 | admin@example.com |
| `buyer01` | 采购 | 13800000002 | buyer01@example.com |
| `sales01` | 销售 | 13800000003 | sales01@example.com |
| `wh01` | 仓管 | 13800000004 | wh01@example.com |

**只开发（两个进程）**

```powershell
cd backend;  uv sync --extra embed; uv run uvicorn app.main:app --port 8000
cd frontend; pnpm install; pnpm dev        # http://localhost:4000，/api 代理到 8000
```

`--extra embed` 不能省，本地向量化与精排靠它；服务器上反过来，容器不装这套依赖，走云端 API。

## 实测与规模

| 项 | 值 |
|---|---|
| 业务表 / 菜单码 / 页面 | 38 / 30 / 32 |
| 测试 | 365 条，`uv run pytest` 约 5 分钟 |
| 冷启动 | 18 秒（`compose down` 到 api healthy，含 `alembic upgrade head`） |
| 稳态内存 | ≈ 150 MiB（api 102 + db 45 + web 4） |
| 镜像 | api 457 MB / web 78 MB（Python 依赖 130 MB，没装 torch） |
| E2E | 一条人工链跑通，12 秒 |

技术栈：Python 3.12 · FastAPI · SQLAlchemy 2.0 异步 · PostgreSQL 16 + pgvector · Vue 3.5 + Element Plus · Docker Compose。
鉴权走 PyJWT + httpOnly Cookie + CSRF 双重提交 + `token_version` 会话撤销。

## 已知限制

1. **服务器上没有本地模型算力。** 本地那套要 2 GB 以上，这台机器只有 1.6 GB；实测光加载精排就要
   758 MB、10 对文本排一次 2.9 秒。所以只走云端 API，没配 key 时退到关键词检索并**明确拒答**。
2. **依赖扫描还剩 3 条 moderate**：`echarts`（要跨大版本）与 `element-plus`（上游暂无补丁），
   外加一个没用到的传递依赖 `i18next`。
3. **不做**：DAG / 节点编排（高级智能体是固定链）、多租户切换、移动端、销售应收与退货、出库预占。
   理由在 `docs/plan-changes.md`。
4. **E2E 不进 CI**：装浏览器每次多 3~5 分钟，`pnpm e2e` 手动跑。
5. **没有附件卷**：知识库只存解析后的文本，原始文件不落盘。
6. 个人练习项目，**不用于生产**。

## 目录与文档

```
backend/   FastAPI 应用（app/）、迁移（alembic/）、脚本（scripts/）、测试（tests/）
frontend/  Vue 3 前端（src/）、E2E（e2e/）
deploy/    docker-compose.yml、两个 Dockerfile、nginx.conf、bootstrap / smoke / bench
seed/kb/   知识库语料：6 篇制度 / 流程 / 手册，切 42 块
docs/      plan.md（施工基线）、plan-changes.md（每条决策的理由）、phases/（每期做了什么、怎么验的）
```

提交前跑门禁，命令与 `.github/workflows/ci.yml` 一致：

```bash
cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy app && uv run pytest -q
cd frontend && pnpm ts:check && pnpm build
```

> `pytest` 会 TRUNCATE 业务表（与 dev 共库），跑完重灌：`reset_demo.py --yes` + `kb_reseed.py`（后者要后端在跑）。
