# 企业 AI 工作台

一个能真跑起来的 ERP 演示系统：采购申请 → 审批 → 收货 → 库存 → 应付 → 付款，
上面盖一层受约束的 AI 助手。**AI 只出草稿，落库、审批、收货、付款一律由人点。**

在线演示 <http://120.24.67.82:8080>　账号 `admin` / `Eaw@2026demo`
（另有 `buyer01` 采购、`sales01` 销售、`wh01` 仓管，用来看同一份数据在不同权限下长什么样）

![工作台](docs/evidence/readme/workbench.png)

## 这是什么

起点是一个问题：ERP 里的 AI 到底能替人做多少事？我给自己的答案是——查数据、写结论可以，
动业务数据不行。所以模型能查库存、查历史价、查供应商账期，然后给出"铝板 2mm 建议补 10 个"
这样的草稿；它不能建单、不能改数据、不能审批。人看过依据、点确认，采购申请才真的落地。

这条边界不是写在文档里的约定，是代码结构：`app/ai/policy.py` 里 `write` 档在注册表层面直接抛异常，
审批 / 收货 / 付款只有人工接口，确认接口只收 `draft_id + version + idempotency_key`（不收前端回传的金额和明细，
后端自己重算）。每笔 AI 动作——调了哪个工具、传了什么参数、耗时多少、有没有降级——都记在 `ai_action` 里。

业务侧不止采购。客户与公海、销售订单与出库、生产工单、合伙人分利、风险台账、知识库问答、
消息中心、批量导入导出都在，一共 38 张业务表、30 个菜单码、32 个页面。

## 界面

**AI 草稿箱** —— 每条建议都带依据，能点回具体表和字段（`md_item#2.purchase_price`）。
底部只提交版本号和幂等键，金额由后端重算。

![AI 草稿](docs/evidence/readme/ai-draft.png)

**采购审批** —— 通过后单据版本 v1 → v2，审批人、时间、意见单独落一张表，老单据不回改。

![采购审批](docs/evidence/readme/purchase.png)

**知识库问答** —— 先召回、再精排，命中分数低于 0.5 就明确拒答，不猜。回答下面挂着两条引用和分数。

![知识库问答](docs/evidence/readme/kb-ask.png)

**设置 · 模型接入** —— 对话 / 向量 / 精排三组端点与密钥，密钥加密存库、页面只回显尾四位。
空着表示跟随 `.env`，页面填了就覆盖 `.env`。

![模型接入](docs/evidence/readme/settings.png)

**组织管理** —— 员工 / 部门 / 角色三页；数据范围（全企业 / 本部门 / 仅本人）跟着角色走。

![组织管理](docs/evidence/readme/org.png)

## 架构

部署只有三个容器，nginx 同源反代，省掉了 CORS 和 Cookie 跨域那些事：

```mermaid
graph LR
  B["浏览器<br/>Vue 3 + Element Plus"] -->|"80"| W["web<br/>nginx + 静态包"]
  W -->|"/api 反代"| A["api<br/>FastAPI + Uvicorn"]
  A -->|"SQL"| D[("PostgreSQL 16<br/>+ pgvector")]
  A -.->|"可选，local / remote / off"| M["模型服务<br/>百炼 / DeepSeek"]
```

后端是分层的，路由只管参数与权限，业务规则在 `services/`，AI 在 `app/ai/` 里单独一层：

```mermaid
graph TD
  api["app/api/v1 · 路由、菜单码、数据范围"] --> svc["app/services · 业务规则与事务"]
  api --> ai["app/ai · 网关、工具注册表、草稿"]
  ai --> svc
  svc --> db["app/models · SQLAlchemy 2.0"]
```

AI 问一句到底发生了什么：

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

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.12 + FastAPI + SQLAlchemy 2.0（异步）+ Alembic + Pydantic 2 |
| 数据 | PostgreSQL 16 + pgvector（唯一存储，没有 SQLite 降级路径） |
| 前端 | Vue 3.5 + Vite 6 + Element Plus（起点 vue-element-plus-admin v2.10.0，锁 commit） |
| 鉴权 | PyJWT + httpOnly Cookie + CSRF 双重提交 + `token_version` 会话撤销 + 登录限流 |
| AI | OpenAI 兼容网关，四条降级路径；向量与精排各三档 `local / remote / off` |
| 部署 | Docker Compose 三容器，nginx 同源反代 |

## 跑起来

**整栈（三容器）**

```bash
git clone https://github.com/ColdZeda/enterprise-ai-workbench.git && cd enterprise-ai-workbench
bash deploy/bootstrap.sh          # 生成 .env（随机口令与密钥）→ 起 db / api / web
# 需要演示数据时（会清库）
docker compose -f deploy/docker-compose.yml exec api python scripts/reset_demo.py --yes --force
docker compose -f deploy/docker-compose.yml exec api python scripts/kb_reseed.py
```

打开 `http://<IP>:8080`，用 `admin` / `Eaw@2026demo` 登录。自检脚本 `bash deploy/smoke.sh`
会看容器状态、静态页、API 健康、登录和内存。

**只开发（两个进程）**

```powershell
cd backend;  uv sync --extra embed; uv run uvicorn app.main:app --port 8000
cd frontend; pnpm install; pnpm dev        # http://localhost:4000，/api 代理到 8000
```

`--extra embed` 不能省，本地向量化与精排靠它。服务器上反过来：容器不装这套依赖，
默认走云端 API，没有 key 时退到关键词检索。

## 规模与实测

| 项 | 值 |
|---|---|
| 业务表 | 38 张（迁移到 0013，up / down / up 三遍都验过） |
| 菜单码 / 路由页 | 30 / 32 |
| 测试 | 363 条，`uv run pytest` 约 5 分钟 |
| 冷启动 | 18 秒（`compose down` 到 api healthy，含 `alembic upgrade head`） |
| 稳态内存 | ≈ 150 MiB（api 102 + db 45 + web 4，`docker stats` 实测） |
| 镜像 | api 457 MB / web 78 MB（Python 依赖 130 MB，没装 torch） |
| E2E | 一条人工链：登录 → 建单 → 提交 → 审批 → 收货 → 回列表确认，12 秒 |

## 已知限制

1. **服务器上没有本地模型算力。** 本地那套（bge-m3 + 精排）要 2 GB 以上，这台机器只有 1.6 GB；
   实测光加载精排就要 758 MB、10 对文本排一次 2.9 秒。所以服务器只走云端 API。
   没配 key 时会退到关键词检索，并且**明确拒答**——拿不到可信的精排分就不断言，总比乱答好。
2. **依赖扫描还剩 3 条 moderate。** `vue` 与 `vue-i18n` 已升到无洞版本；没修的是 `echarts`
   （要跨大版本）和 `element-plus`（上游暂无补丁），以及一个没用到的传递依赖 `i18next`。
3. **不做的事**：DAG / 节点编排（高级智能体是固定链）、多租户切换、移动端、销售应收与退货、
   出库预占。理由在 `docs/plan-changes.md`，不是"以后再说"。
4. **E2E 不进 CI。** 装浏览器每次多 3~5 分钟，对单人项目不划算；`pnpm e2e` 手动跑。
5. **没有附件卷。** 知识库只存解析后的文本，原始文件不落盘，所以没有"附件备份"这一项。
6. 这是个人练习项目，**不用于生产**。它想说明的是"AI 在业务系统里该站在哪个位置"。

## 目录

```
backend/   FastAPI 应用（app/）、迁移（alembic/）、脚本（scripts/）、测试（tests/，363 条）
frontend/  Vue 3 前端（src/）、E2E（e2e/，Playwright）
deploy/    docker-compose.yml、两个 Dockerfile、nginx.conf、bootstrap / smoke / bench
seed/kb/   知识库语料：6 篇制度 / 流程 / 手册，切 42 块
docs/      plan.md（施工基线）、plan-changes.md（每条决策的理由）、phases/、evidence/（截图）
```

## 文档

- `docs/plan.md` —— 施工基线：边界、表结构、接口、技术决策（§12）
- `docs/plan-changes.md` —— 每条改动的前后对比与理由，近 40 条
- `docs/phases/phase*.md` —— 每期做了什么、怎么验的、截图在哪
- `STATUS.md` —— 当前进度与下一步

## 开发门禁

命令与 `.github/workflows/ci.yml` 一致，提交前跑一遍：

```bash
cd backend
uv run ruff check . && uv run ruff format --check . && uv run mypy app && uv run pytest -q
cd ../frontend
pnpm ts:check && pnpm build
```

> `pytest` 会 TRUNCATE 业务表（测试和 dev 共用一个库），跑完重灌：
> `uv run python scripts/reset_demo.py --yes` + `uv run python scripts/kb_reseed.py`（后者要后端在跑）。
