# 企业 AI 工作台（AI-ERP，可运行演示）

> 给 AI 加业务约束的 ERP：**AI 只出草稿，落库、审批、收货、付款永远由人点**。
> FastAPI + PostgreSQL(pgvector) + Vue 3，一条命令起全栈。

演示地址：<http://120.24.67.82:8080>（2 vCPU / 1.6 GB 的阿里云机器，`admin` / `Eaw@2026demo`，另有 `buyer01` `sales01` `wh01`）

![工作台](docs/evidence/phase4/deploy-workbench.png)

---

## 这是什么

一个能真跑起来的采购到付款系统，重点是**把 AI 放在受控的位置**上：

| 红线 | 落在哪儿 |
|---|---|
| AI 永不直写业务表 | 模型产出只能落 `ai_draft`，确认接口只收 `draft_id + version + idempotency_key` |
| AI 永不删除、永不审批 | `write` 档工具在注册表里直接 `raise`；审批/收货/付款只有人工 API |
| 工具边界由服务端定 | `app/ai/policy.py` + 场景白名单，模型指定的工具一律不认 |
| 每笔 AI 动作留痕 | `ai_action` 台账：工具、参数、耗时、降级原因、trace_id |
| LLM 调用不进事务 | 取数 → 关事务 → 调模型 → 新事务落账 |

配套的"人话"部分也做了：采购申请 → 单级审批 → 整单收货 → 库存流水 → 应付 → 付款（幂等），
外加 CRM、销售出库、生产工单、合伙人分利、风险台账、知识库问答、智能体搭建与消息中心。

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.12 + FastAPI + SQLAlchemy 2.0（异步）+ Alembic + Pydantic 2 |
| 数据 | PostgreSQL 16 + pgvector（唯一存储，无 SQLite） |
| 前端 | Vue 3.5 + Vite 6 + Element Plus（起点 vue-element-plus-admin v2.10.0，锁 commit） |
| 鉴权 | PyJWT + httpOnly Cookie + CSRF 双重提交 + 会话撤销（`token_version`） |
| AI | OpenAI 兼容网关，四条降级路径；向量/精排各三档 `local / remote / off` |
| 部署 | Docker Compose 三容器（db / api / web），nginx 同源反代 |

## 一条命令跑起来

### 服务器 / 本机全栈（三容器）

```bash
git clone https://github.com/ColdZeda/enterprise-ai-workbench.git && cd enterprise-ai-workbench
bash deploy/bootstrap.sh          # 生成 .env（随机口令与密钥）→ 起 db/api/web
# 灌演示数据（**会清库**，只在需要时跑）
docker compose -f deploy/docker-compose.yml exec api python scripts/reset_demo.py --yes --force
docker compose -f deploy/docker-compose.yml exec api python scripts/kb_reseed.py
```

打开 `http://<IP>:8080`，用 `admin` / `Eaw@2026demo` 登录。
自检：`bash deploy/smoke.sh`（容器状态、静态页、API 健康、登录、内存）。

### 纯开发（两个进程）

```powershell
cd backend;  uv sync --extra embed; uv run uvicorn app.main:app --port 8000
cd frontend; pnpm install; pnpm dev        # http://localhost:4000，/api 代理到 8000
```

> `--extra embed` 不能省：本地向量化/精排靠它。**服务器上反过来**：容器不带这套依赖，
> `EAW_EMBED_PROVIDER=off`，省下 1.5 GB 镜像与内存。

## 实测（2 vCPU / 1.575 GiB / 40 GB 磁盘，阿里云）

| 项 | 实测值 | 说明 |
|---|---|---|
| 冷启动 | **18 秒** | `compose down` 后 `up -d` 到 api healthy，含 `alembic upgrade head` |
| 稳态内存 | **≈ 97 MiB** | api 69 MiB + db 25 MiB + web 3 MiB（`docker stats`，验收线是 600 MB） |
| 知识库问答 | **171 ms** | 关键词兜底（无模型算力），返回候选并**明确拒答**，见"已知限制" |
| E2E 关键路径 | **12 秒** | 登录 → 建申请 → 提交 → 审批 → 收货 → 回列表确认已收货，跑在部署环境上 |
| 镜像 | api 102 MB / web 21 MB | 只装运行期依赖；`uv sync --no-cache` 后再减 120 MB |

## 已知限制（不粉饰）

1. **服务器上没有模型算力**：`EAW_EMBED_PROVIDER` / `EAW_RERANK_PROVIDER` 都是 `off`。
   知识库问答会返回候选但**拒答**（`reason=no_reranker`）——这是设计：
   没有可信的精排分就不断言"能答"，总比乱答好。配 `EAW_LLM_*` 与 remote 端点后才会真答。
2. **依赖扫描**：`pnpm audit --prod` 还剩 3 条 moderate。`vue` / `vue-i18n` 已升到无洞版本；
   未修的是 `echarts`（要跨 5→6 大版本）与 `element-plus`（上游无补丁），
   以及没用到的 `i18next`（纯传递依赖）。理由见 `docs/plan-changes.md` D-024。
3. **不做的事**：DAG / 节点编排（高级智能体是固定链）、多租户切换、移动端、销售应收与退货、
   出库预占、`kb_doc_version`（版本历史已经是 `kb_document` 的行）。
4. **E2E 只做一条人工链且不进 CI**：CI 装浏览器每次多 3~5 分钟，对单人项目是净负担；
   `pnpm e2e` 本地/部署后各跑一次，够用。
5. **没有附件卷**：知识库只存解析后的文本，原始文件不落盘，所以不存在"附件备份"这一项。

## 关键设计决策（摘要，全文在 `docs/plan.md` §12 与 `docs/plan-changes.md`）

| 决策 | 一句话理由 |
|---|---|
| 确认协议只收 `draft_id + version + key` | 客户端回传 payload/diff 等于让前端决定写什么 |
| 付款幂等用唯一约束兜底 | 应用层判重挡不住并发，数据库才是最后一道 |
| 收货整单 + 部分唯一索引 | 一张单收两次是事故，不是功能 |
| 高级智能体 = 固定链 JSONB | 参照项目的 DAG 是空壳；我们要的是"可解释的几步" |
| 库存预警是台账不是规则表 | 阈值只有一条公式（安全库存 × 系数），再建规则表就是双真相 |
| 导入导出整批全有或全无 | 半截数据比失败更难收拾 |

## 目录

```
backend/   FastAPI 应用（app/）、迁移（alembic/）、脚本（scripts/）、测试（tests/，319 条）
frontend/  Vue 3 前端（src/）、E2E（e2e/，Playwright）
deploy/    docker-compose.yml、两个 Dockerfile、nginx.conf、bootstrap/smoke/bench 脚本
seed/kb/   知识库语料（6 篇制度/流程/手册，切 42 块）
docs/      plan.md（施工基线）、plan-changes.md（改动理由）、phases/、evidence/（截图）
```

## 开发门禁

提交前跑这六条，命令与 `.github/workflows/ci.yml` 一字不差：

```bash
cd backend
uv run ruff check . && uv run ruff format --check . && uv run mypy app && uv run pytest -q
cd ../frontend
pnpm ts:check && pnpm build
```

> `pytest` 会 TRUNCATE 业务表（测试与 dev 同库），跑完重灌：
> `uv run python scripts/reset_demo.py --yes` + `uv run python scripts/kb_reseed.py`（后者要后端在跑）。
