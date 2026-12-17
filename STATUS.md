# STATUS

> 更新于 2026-12-17（下午补 README）。滚动覆盖，不追加历史。目标：10 秒读完。

## 接手清单（上下文压缩后从这里开始）

1. 读 `AGENTS.md`（红线 + §5 环境陷阱 + **§6 我自己反复犯的错**）→ 本文件 → `docs/plan.md` §1/§12 → `docs/phases/phase6.md`
2. **期一、期二封口，期三全部完成**（3-前置 / 3A-1 / 3A-2 / 3B / **3C**，证据分七段在 `phase3.md`）。
   下一站是**期四**（部署已降为可选：本地三容器 + 2C2G 只验 `remote` 档，见 D-012）。
   RAG 的取舍、实测数据和对外口径在 `docs/candidates.md` 的「3A-1 知识库：RAG 取舍与口径」，
   **改检索前先读那一节**——拒答阈值 0.5 的依据和"为什么 prod 不跑精排"都在里面
3. 动手前先跑一遍确认环境没坏：
   ```powershell
   cd repo\deploy; docker compose up -d db        # Docker Desktop 要先启动
   cd ..\backend; uv run pytest -m "not db"       # 不连库的快速自检
   uv run pytest                                  # 全量 365 passed，约 5 分钟
   ```
   ⚠️ 跑完测试要重灌（测试与 dev 同库，夹具会 TRUNCATE）。`app.seed` **不是**重置脚本，用这两条：
   `uv run python scripts/reset_demo.py --yes`（清 38 张表 + 5 个序列 + 灌种子）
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

**期一 封口 · 期二 封口 · 期三 完成 · 期四 收官 · 期四补丁 封口 · 期六 试用反馈（2026-12-17，封口并上线）**

- `docs/phases/phase1.md`：任务与门槛全勾（含备份恢复演练），已封口
- `docs/phases/phase2.md`：同上，含前端五件与无 key 降级演示
- `docs/phases/phase3.md`：3-前置四段 + **3A-1 / 3A-2 / 3B / 3C** 全勾，证据八段；
  **门槛 7/7 全勾**（最后两条 2026-12-01 补：并发 409 与越权，见第八段与 `plan-changes.md` D-017）
- `docs/phases/phase4.md`：**4A / 4B / 4C-1 / 4C-2 / 4D 全部完成**（证据各一节），**门槛 7/7 全勾**
- `docs/phases/phase4-1.md`：**已封口**。A 配置落点 / B 检索档位可切 / C 旧向量处置 / D 密钥页 /
  E 组织管理（员工·部门·角色，已挪成顶级分组「组织管理」）+ **上线** + **门槛全勾**（含真 key 的
  `remote` 三档、服务器回退、换账号看菜单、**停用/启用真点了一遍**）。决策见 `plan-changes.md`
  **D-025 ~ D-039**
- ✅ 4A / 4B / 4C-1 / 4C-2 / 4D 的提交见本节下方 CI 段；全量测试 **363 passed**
  （期四补丁 B 加 9 条、C 加 6 条、D 加 16 条、E 加 3 条、D-039 加 5 条）
- ✅ **仓库侧收尾（2026-12-02 20:xx）**：`README.md` 重写成对外版本——mermaid 部署图 + 后端分层图 +
  「AI 问一句」时序图、6 张界面截图（`docs/evidence/readme/`）、实测数字全部重测
  （镜像 457 MB / 78 MB、稳态内存 ≈150 MiB）、已知限制按现状改写；服务器补上 D-039 镜像
- ✅ `docs/phases/phase6.md`（2026-12-17，**已封口／已上线**）：用户试用的 7 个问题——
  四个账号的资料 / 纯黑头像 / 口令 `testtest` / 个人中心回显已修（D-040，`70c03d2`）；
  `sales01` 合伙人页 403（D-041：`hasMenu('system:user')` 守卫）与 `wh01` 收货链三层
  （D-042：前端守卫 + 接口带 `supplier_name` + `inv:stock` 待收货入口 / 跨部门收货与撤销）**已修并上线 `45092a3`**；
  还没做：个人中心保存 / 改密 / 头像上传、锁屏「Archer」。
- ✅ **期六收尾（2026-12-17 01:2x）**：用户 01:12 验收 → 提交 `45092a3`（双远端已推）→
  CI [run 49856574401](https://github.com/ColdZeda/enterprise-ai-workbench/actions/runs/49856574401) 双绿 →
  服务器换源码 + 镜像、三容器 healthy、`alembic current=0013`、smoke 全过。服务器原本还是旧资料 / 旧口令，
  已 `reset_demo --yes --force` 重灌（4 账号 / `testtest` / 新手机号邮箱 / 纯黑头像）并 `kb_reseed`（6 篇 42 块）。
  线上 API 与 Playwright 验过 `sales01` 合伙人页无 403、`wh01` 跨部门收货 / 撤销通过；服务器也留了 1 张
  已批准未收货的 `PR-20261217-0003` 给 wh01 试收货。README 未改（当时按用户要求）；
  **下午用户后补要求补齐 README**：四个演示账号与统一口令 `testtest`、账号表（角色 / 手机号 / 邮箱）、
  测试数 363→365 已更新并推双远端（D-042.5，docs-only `[skip ci]`）。旧口令 `Eaw@2026demo` 在 `70c03d2`
  时已从 README 正文去掉，这次核对本地 / GitHub / Gitee 三处一致。
- ⚠️ 但 `pytest` 本地 **4 次里红过 1 次**：`test_kb_api.py::test_user_without_menu_is_forbidden`
  期望 403 拿到 401 `TOKEN_INVALID`。同用例单跑、其后 4 次全量跑、CI 都是绿的，**未复现未定位**，
  存疑点写在 `docs/candidates.md` 工程表。真再红，先拿 CI 日志里那句完整断言再动手
- 另一起**已定位并修掉**的假红：`test_agent.py` 把时刻写死成 `2026-12-01 08:00`，
  而"当天不再触发"比的是**日期**——跨过午夜必红（2026-12-02 00:39 撞上）。已改成"今天 08:00"（`e4aea01`）
- 另：`.scratch/` 下是临时验证脚本（**在 .gitignore 里**，不进 Git）：`make_reqonly.py` / `prep_marks.py` /
  `kb_provider_probe.py`（期四补丁 B：档位解析）/ `ai_secret_roundtrip.py`（D：存 key → reset_demo → key 还在）

**两个远端都在**：<https://github.com/ColdZeda/enterprise-ai-workbench>（`origin`，主）
+ <https://gitee.com/ColdZeda/enterprise-ai-workbench>（`gitee`，镜像）。tag `phase2` / `phase3` / `phase4` / `phase4-1` / `phase6` 都已推。
**最新 CI 绿点：`45092a3`**（[run 49856574401](https://github.com/ColdZeda/enterprise-ai-workbench/actions/runs/49856574401)，
2026-12-17 01:14:54→01:20:44，双 job 全绿：backend 5 分 46 秒 / frontend 63 秒）；
上一个绿点 `70c03d2`（[run 49844716482](https://github.com/ColdZeda/enterprise-ai-workbench/actions/runs/49844716482)，
2026-12-17，backend 5 分 43 秒 / frontend 53 秒）：D-040。
更早的绿点 `dd67c1c`（[run 46751602178](https://github.com/ColdZeda/enterprise-ai-workbench/actions/runs/46751602178)，
2026-12-02 05:41→05:47）：D-039 回显那一轮，**363 测试**（backend 6 分 6 秒、frontend 47 秒）。
上一个绿点 `892d45b`（[run 46738707504](https://github.com/ColdZeda/enterprise-ai-workbench/actions/runs/46738707504)，
2026-12-02 04:31→04:37）：组织管理挪成顶级分组那一轮，**358 测试**。
上一个绿点 `ac4eeab`（[run 46732125915](https://github.com/ColdZeda/enterprise-ai-workbench/actions/runs/46732125915)，
03:57→04:03）：D-036 / D-037 那一轮。
再上一个 `c0e5270`（[run 46710087719](https://github.com/ColdZeda/enterprise-ai-workbench/actions/runs/46710087719)，
2026-12-02 02:02→02:09）：backend 全过（`ruff check .` / `ruff format --check .` / mypy / 迁移 up-down-up /
**353 测试**）+ frontend 全过（锁定安装 / vue-tsc / 生产构建，56 秒）——这一轮就是期四补丁上线那次推送。
上一个绿点 `f2e21a1`（[run 46699649564](https://github.com/ColdZeda/enterprise-ai-workbench/actions/runs/46699649564)）：
backend 16 步全过（5 分 12 秒）+ frontend 11 步全过（57 秒）。
期四补丁的绿：`b29b5d7`（开题文档 run 46651684311）、`1659ca4`（A，run 46655482794）、
`1e75c97`（A 文档，run 46656575917）、`ba570b8`（B，run 46664854367）、`1e05fc1`（C，run 46672905088）、
`0af45ea`（E + format 修正，run 46698223052）。
⚠️ 期间红过两次，都是"门禁跑早了"：`57a1ab3` 红在 `ruff lint`（F401）、`9f4e49a` 红在 `ruff format 检查`，
各自用 `5a41385` / `0af45ea` 修掉；根因已补进 `AGENTS.md` §6 #9。
4C-2 的 feat 提交 `9c78e93` 自己那轮被紧随的 docs 推送按 `concurrency: cancel-in-progress` 取消了，
所以不另报一次绿——`3a9b17b` 的树本来就含这两个提交。
更早的绿：`3a9b17b`（311 测试，[run 46621726709](https://github.com/ColdZeda/enterprise-ai-workbench/actions/runs/46621726709)）、
`e0e7111`（295，[run 46521251091](https://github.com/ColdZeda/enterprise-ai-workbench/actions/runs/46521251091)）、
`223eea3`（295，[run 46517877990](https://github.com/ColdZeda/enterprise-ai-workbench/actions/runs/46517877990)）、`a158ad2`（285）。
⚠️ 查 CI 别用 `/actions/runs` 列表与 `/commits/{sha}/check-runs`：它们会缓存出**假的 `in_progress`**，
定论看 `/actions/runs/{id}` 或 `/actions/runs/{id}/jobs`（`AGENTS.md` §5 #17，4A/4B/4C 三次都遇到；
2026-12-02 还遇到一次"jobs 列表为空就当成跑完了"，得等 `total_count ≥ 1` 再判断）。
更早的 `204bb26`（270）/ `9090280`（258）/ `440456f` 也都是绿的；再往前 **`37e0b74`–`3ff26d3` 连续 10 次红**，红在 `backend: ruff lint`：CI 查整个 `backend/`（含 `scripts/`），我本地只查 `app tests`，
`scripts/probe_kb_*.py` 里 4 个问题一直没暴露。根因与门禁命令已记 `AGENTS.md` §5 #15 与 §6 #9——
**以后门禁命令照抄 `ci.yml`，不自己缩范围**。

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
- **前端 32 个路由页**（`frontend/src/router/index.ts` 里 `component: () => import('@/views/…')` 的条数），
  其中期四 4A 新增 参数配置 / 操作日志，4B 新增 简易智能体 / 高级智能体 / 执行记录，
  4C-1 新增 库存预警（问答历史是问答页里的抽屉，不占路由），
  4C-2 新增 消息中心（`hidden`，不进侧栏，入口在铃铛），
  **期四补丁 E 新增 员工管理 / 部门管理 / 角色管理**（挂在顶级分组「组织管理」下：`/org/users|depts|roles`，
  2026-12-02 从「设置」里挪出来的，见 D-038）
- **期四 4A · 配置与审计**：`sys_config`（5 条种子，2 条真生效、3 条标「预留」）+ `sys_oper_log`
  （中间件在响应之后写、独立会话、只记写操作、`detail` 脱敏截断）+ 设置页两路由（参数配置 / 操作日志）
- **期四 4B · 智能体搭建**：`agent_config`（简易 / 高级两形态，高级＝固定链 JSONB，**不做 DAG**）
  + `agent_exec_record`（一次试跑的完整记录，`steps` 带每步工具/参数/耗时/摘要）+ 3 个子页
- **期四 4C-1 · 库存预警与问答历史**：`inv_stock_warn`（台账，非规则表；阈值＝安全库存 × 系数，
  扫描幂等、恢复自动收口）+ `kb_chat_history`（拒答也记，只给本人看）+ 库存预警页 / 问答历史抽屉；
  **`kb_doc_version` 决定不做**（版本历史已是 `kb_document` 的行，见 D-020.1）
- **期四 4C-2 · 消息中心与批量导入导出**：消息中心整页（未读/全部、点开即已读、跳关联单据；
  **不挂菜单码**，见 D-021.4）+ `/io` 三组接口（模板 / 导入 / 导出，客户 + 物料两个模板，
  CSV 带 BOM、GBK 回退、公式注入转义、整批全有或全无）+ 两个业务页上的共用组件
- **期四补丁（phase4-1）· 五块**：A 配置落点（compose `env_file`，AI 三组变量真进容器）·
  B 检索档位页面可切（`app/kb/providers.py` 唯一解析点，页面设置覆盖 `.env`，能力检测不发请求）·
  C 旧向量处置（`vector_status` 第 4 档「未启用」+ 迁移 `0013` + 全部重灌）·
  D 模型密钥页（HKDF→Fernet 加密存库、write-only 掩码、连通性测试三条限制）·
  E 组织管理三页（员工 / 部门 / 角色，写操作仅超管）。**决策 D-025 ~ D-037**，
  **2026-12-02 已上线**（两个镜像重建、`0013` 跑过、smoke 五项全过）；
  同日夜把模型换成在售的 `deepseek-flash` / `qwen3.7-text-embedding-flash` / `qwen3.7-text-rerank`，
  让精排 key 留空即沿用向量那串（D-036），**`remote` 档已真跑通**；
  又把本地/云端模型名拆成两个字段（D-037，修掉"切到 local 却显示 qwen"），镜像已再次重建上线
- **24 → 38 张业务表、30 个菜单码、365 个测试通过**，ruff / mypy strict（126 文件）干净；
  前端 `ts:check` 与 `build` 通过

真机验证过的两条主线（截图在 `docs/evidence/`）：

1. **AI 线**：无 key 问答 → 建议卡 → 表单 → 草稿（2150.00）→ 确认 → 采购申请
2. **人工线**：建单 PR-20261129-0004（35.00）→ 提交 → 审批 → 整单收货 RC-…-0003 →
   IT-001 库存 600→700 → 应付 35.00 → 付款 800 + 1087 → 付清

低权限也验过：`sales01` 只有 `workbench:todo`，菜单收敛到 1 项、建单/审批/付款按钮全部不出现。

未做（登记在 `docs/candidates.md`，不是承诺）：

- 组织管理页面（部门/角色/员工），后端接口早已就绪
- 分批完工入库（要批次表）、工单从订单自动生成、销售应收 / 退货/红冲、出库预占
- 期四（**部署已降为可选**，见 `plan-changes.md` D-012：只做本地三容器 + 服务器 `remote` 档实测）
- 表数口径：plan §3.1 目标 **39 张**，现状 **38 张**——差的正是 `kb_doc_version`，
  **决定不做**（版本历史已经是 `kb_document` 的 `title + version` 行，见 `plan-changes.md` D-020.1）

## 下一步

**期一到期四全部完成**（期四 2026-12-02 收官：加固 + 三容器 + 2C2G 实测 + README）。
**期四补丁（phase4-1）已封口并收尾**；期五展示包改由用户自己做（见第 11 条）。

1. ~~期三全部~~ ✅（2026-12-01 3C 收尾）
2. ~~期四 4A · 基础配置与审计~~ ✅（2026-12-01）
3. ~~期四 4B · 智能体搭建~~ ✅（2026-12-01）
4. ~~期四 4C-1 · 库存预警与问答历史~~ ✅（2026-12-01）
5. ~~期四 4C-2 · 消息中心 + 批量导入导出~~ ✅（2026-12-02）
6. ~~期四 4D · 加固~~ ✅（2026-12-02：附件护栏 7 条用例、依赖 9→3、E2E 一条链、迁移演练 38→0→38）
7. ~~期四 · 交付~~ ✅（2026-12-02：三容器 <http://120.24.67.82:8080>，冷启动 18 s / 内存 ≈97 MiB，README 重写）
8. ~~期四补丁~~ ✅ **封口（2026-12-02）**——`docs/phases/phase4-1.md`，五块 + 上线 + 门槛全勾：
   ~~A 配置落点~~ ✅（2026-12-02：compose 改 `env_file: .env`，`EAW_EMBED_BASE_URL` / `EAW_RERANK_*`
   现在真进容器了；两份 `.env.example` 补全对话 / 向量 / 精排三组）→
   ~~B 检索档位页面可切~~ ✅（2026-12-02：`app/kb/providers.py` 唯一解析点，页面设置覆盖 `.env`、
   能力检测不发请求、本地不可用按开关退云端/退 off 并写明原因；切档清三处缓存；9 条用例）→
   ~~C 旧向量处置~~ ✅（2026-12-02：迁移 `0013` 给 `vector_status` 加第 4 档「未启用」、
   顺手带 `sys_config.is_secret`；检索按指纹过滤有用例钉住；「全部重灌向量」同步执行、
   off 时直接 400、上限 50 篇；6 条用例）→
   ~~D 密钥页~~ ✅（2026-12-02：三组 base_url/key/model 加密存库（HKDF→Fernet）+ write-only 掩码 +
   连通性测试（只 http(s) / 5 秒 / 拒绝 169.254.0.0/16）+ `reset_demo` 保留密钥行；16 条用例）→
   ~~E 组织管理~~ ✅（2026-12-02：员工 / 部门 / 角色三页；写操作一律 `require_super`；
   `GET /org/menus` 给角色页渲染中文菜单名；3 条用例）
9. ~~期四补丁收尾~~ ✅ **全部做完（2026-12-02 04:xx）**：
   ① 服务器同步（两个镜像重建上线、`0013` 跑过、smoke 全过）；
   ② 门槛两条（`remote` 三档真 key、`buyer01` 换账号看菜单）；
   ③ 模型换成在售的 `deepseek-flash` / `qwen3.7-*`，精排 key 留空沿用向量那串（D-036）；
   ④ 本地/云端模型名拆开，切到 local 不再显示 qwen（D-037）；
   ⑤ 组织管理从「设置」挪成顶级分组（D-038）。
   服务器镜像已重建成这三条决策之后的代码，**dev 与服务器行为一致**。
10. ~~期四补丁收尾两件小事~~ ✅ **做完（2026-12-02 05:2x）**：
    ⑥ 「模型接入」回显补上 `.env` 那半（D-039）——`.env` 配好时三行现在写「已就绪 · .env」，
    端点/模型名空框里提示「跟随 .env：xxx」，三个「测试」在 `.env` 模式下也点得动（对话 852 ms / 向量 268 ms / 精排 279 ms）；
    ⑦ 组织管理「停用/启用」真点了一遍：停 `buyer01` → 登录 403「账号已被禁用，请联系管理员」（登录页 toast 原文一致）、
    `sales01` 照常能登 → 启用回来立刻 200。
11. **期五 · 展示包 → 由用户自己做（2026-12-02 定，不在本仓库范围）**：静态展示页、截图组、
    总集/导航页都由用户决定与实施；本项目只负责"代码与文档到 `phase4-1` 收尾"。
    仓库侧该留的接口人已经拿到：`docs/evidence/` 里 20+ 张现成截图、`README.md` 的定位与实测数据、
    `docs/phases/phase4-1.md` 的「证据」各节（图 + 原文说明）可直接取用。
    原先计划的 `scripts/demo_up.ps1` / 90 秒脚本 / 录屏 / Pages 一并不做（验收口径「15 分钟点完动线」
    仍以 README 的启动段落为准）
12. ~~期六 · 试用反馈~~ ✅ **封口并上线（2026-12-17）**——`docs/phases/phase6.md`。
    **D-040**（`70c03d2`，CI run 49844716482 双绿）：4 个账号的手机号 / 邮箱（13800000001~04 / @example.com）、
    口令 `testtest`、纯黑头像、个人中心回显。
    **D-041 / D-042**（`45092a3`，CI run 49856574401 双绿）：
    ① `sales01` 合伙人页 → `loadUsers()` 前加 `hasMenu('system:user')` 守卫，没有就不请求 `/org/users`；
       改法 2（候选人接口）不做，candidates 标「非必要」；不给销售 `system:user`。
    ② `wh01` 收货页三层 → `Receipts.vue` lookups 权限守卫 + `Promise.allSettled`；`RequestOut` / `ReceiptOut`
       带 `supplier_name`；新增 `GET /purchase/receipts/pending`（`inv:stock`，全企业已通过未收满，带 `items`），
       `post_receipt` / `reverse_receipt` 用 `get_request(check_scope=False)` 跨部门收货 / 撤销。
    验证：`pytest` **365 条**全过（原 363 + 2 条新用例）；ruff / mypy / `ts:check` / `build` 过；
    本地 Playwright：`sales01` 无 403、能给自己登记；`wh01` 待收货 → 整单收货 → 收货单 → 撤销 → 待收货全通。
    **上线（2026-12-17 01:26~01:28）**：源码 + 新镜像上服务器（eaw-api / eaw-web force recreate，三容器 healthy，
    `0013` 不变，smoke 五项全过）；`reset_demo --yes --force`（保留 1 条密钥配置）后重灌到 4 账号 / `testtest` /
    新手机邮箱，再 `kb_reseed` 6 篇 42 块；公网 API 验旧口令 401、新口令 200、`sales01` 调 pending 403，
    buyer01 建并审批 → wh01 跨部门收货 `RC-20261217-0003` → 撤销 → 待收货回 1；公网 Playwright 两个页面无 403。
    dev 与服务器各留 1 张已批准未收货的 `PR-20261217-0003` 给 wh01 试收货（非种子，重灌会清掉）。
    还没做：个人中心保存 / 改密 / 头像上传、锁屏「Archer」等（见 candidates）。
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

**没有硬卡点，也没有待办了**（远程仓库、CI 双 job、备份演练、期四补丁上线与门槛全部闭环）。

- ✅ **`GET /org/menus` 保留**（2026-12-02 用户确认）：只读接口，给角色页渲染 30 个菜单码的中文名；
  30 个码只在 `app/core/menus.py` 一处维护，加码不用改前端。

~~门槛两条~~ **已全部补完（2026-12-02 04:0x）**：

- ✅ `off → remote` / `remote → local`（dev，真 key）：6 篇用 `qwen3.7-text-embedding-flash` 重灌、
  指纹 `remote:qwen3.7-text-embedding-flash`；切 `off` 后 6 篇仍是「已向量化」，切回 `remote` 立刻可用；
  切 `local` 后变「过期 6」并黄条提示。真问答命中 1 条、`0.665`、引《采购管理办法》第三章。
  证据 `docs/evidence/phase4-1/g-*.png`。
- ✅ `local 不可用 → 退 remote`：**在服务器上验的**（容器没装 torch）——选 `local` 后生效仍是
  「云端接口」、来源「自动降级」，原因「这台机器没装本地向量依赖…已按「自动回退」退到 remote」。
  证据 `h-server-local-fallback.png`。
- ✅ 组织管理换账号看菜单：超管给「采购」勾上「库存预警」，`buyer01` 重登后侧栏「库存」下出现该项，
  菜单 9 项、数据范围只看本部门。证据 `h-buyer01-menu.png`。
- 顺带修了"切到 local 却显示 qwen"的显示错误（D-037），现在显示 `bge-m3`：
  `h-local-model-name-fixed.png`。

~~服务器同步~~ **已完成（2026-12-02 01:5x）**：`git archive HEAD` → scp → `~/` 就地解开（`deploy/.env`
原样保留）；`eaw-api` **与 `eaw-web`** 都重建（原计划只提 api 是漏的，B/C/E 都改了前端）；
容器启动时 `Running upgrade 0012 -> 0013`，`alembic current` = 0013；smoke 五项全过；
api 内存 79.85 MiB。细节与证据见 `docs/phases/phase4-1.md` 的「上线 · 服务器同步」一节。

## 已完成（期三 · 3C 生产工单 / 合伙人 / 风险 / 智能体 / 站内消息）

| 组件 | 位置 | 要点 |
|---|---|---|
| 建表 | `alembic/versions/0007~0009` | 9 张：`prod_work_order` / `partner_config` / `partner_settle_rule` / `partner_performance` / `partner_settle_flow` / `biz_risk` / `agent_task` / `agent_exec_log` / `sys_notice`；**23 → 32 张业务表** |
| 工单 | `app/models/prod.py` / `services/prod.py` | 英文状态枚举；完工入库一次全量，`UNIQUE(ref_type, ref_item_id, type)` 兜重复（参照点几次加几次） |
| 分权 | `app/core/deps.py` `compute_principal()` | `partner_config` 的菜单码与数据范围**并进 Principal**（只放大不缩小）；参照存了从不读 |
| 分利 | `app/services/partner.py` | 基数 = 订单金额或业绩金额，`base × ratio`；两条触发口（出库后 / 台账后），**没算成要返回原因** |
| 幂等 | `partner_settle_flow` 两个部分唯一索引 | `(企业, 模式, order_id)` 与 `(企业, 模式, performance_id)` 各一条 |
| 风险 | `app/services/risk.py` / `models/risk.py` | 5 个扫描器 + `fingerprint` 去重；处置过的不翻回，问题消失自动收口；**只有待办中心一个入口** |
| 智能体 | `app/services/agent.py` / `jobs/agent_scheduler.py` | 4 个模板真执行；`manual|daily` + `daily_at`（不引 cron）；模型只写文案，判定全在规则 |
| 站内消息 | `app/services/notice.py` / `models/notice.py` | 唯一发消息入口；3C 只做铃铛（列表 / 未读 / 已读），整页留期四 |
| 接口 | `/prod` `/partner` `/risk` `/agent` `/notice` | 31 个新端点，前缀见 AGENTS §5 #7 |
| 权限 | `app/core/menus.py` | 新增 6 个码（`prod:workorder` / `partner:*` ×4 / `agent:task`），**19 → 25** |
| 前端 | `views/Prod/` · `views/Partner/` · `views/Agent/` · `components/NoticeBell/` | 3 页 + 待办中心风险区 + 顶栏铃铛；合伙人一页 4 tab，路由用 `meta.menus` 任一命中 |
| 测试 | `tests/test_{prod,partner,risk,agent}.py` | 新增 49 条：工单 11 / 合伙人 16 / 风险 11 / 智能体与消息 11 |
| 真机证据 | `docs/evidence/phase3/` | `prod-*.png` / `partner-settle.png` / `risk-workbench.png` / `agent-logs.png` / `notice-bell.png` |

## 已完成（期四 4A · 系统配置 / 操作日志）

| 组件 | 位置 | 要点 |
|---|---|---|
| 建表 | `alembic/versions/0010_sys_config_oper_log.py` | `sys_config`（`UNIQUE(企业, config_key)` + `value_type` CHECK 四值）、`sys_oper_log`（**不设外键**，`user_id=0` = 未认证）；**32 → 34 张** |
| 配置读写 | `app/services/settings.py` | 60 秒进程内缓存 + 写时清缓存；`get_*` 一律带默认值（配置表坏了不该让业务起不来）；`normalise_value()` 按 `value_type` 校验，不猜类型 |
| 审计 | `app/core/middleware.py` + `app/core/audit.py` | 响应之后写、独立 `session_scope()`、写失败只 warning；只记写操作，跳过 `/healthz` 与 `/auth/refresh`；`detail` 来自 `scope["state"]`（**contextvar 跨任务不回流**，见 D-018.4） |
| 真生效的配置 | `purchase.approval_threshold` / `demo.banner` | 前者接进 `services/purchase.py` + `services/draft.py`（默认值仍在代码里）；后者接进工作台横幅（`GET /settings/banner`，无菜单码） |
| 预留的配置 | `kb.reject_threshold` / `stock.warn_ratio` / `system.list_page_size` | 备注写「预留」，页面挂黄 tag——**改它没反应，明说** |
| 权限 | `app/core/menus.py` | 新增 `system:config` / `system:log`（**25 → 27**）；页面拆成两个路由而不是一个页面两个 tab |
| 前端 | `views/Settings/Configs.vue` · `views/Settings/Logs.vue` · `api/settings/` | 参数配置（含模型与环境只读卡片）、操作日志（过滤 + 抽屉看 trace_id） |
| 测试 | `tests/test_settings.py` | 新增 **12 条**（配置真生效 / 审计自动写 / 只记写操作 / 失败也记 / 校验拒绝 / 布尔规范化 / 菜单码分开 / detail 脱敏截断 / 缓存清除） |
| 真机证据 | `docs/evidence/phase4/` | `settings-oper-log.png`（含 `5000 → 100` 的 detail）/ `settings-banner-workbench.png` / `settings-save-toast.png` / `settings-bad-value-400.png` |

## 已完成（期四 4B · 智能体搭建）

| 组件 | 位置 | 要点 |
|---|---|---|
| 建表 | `alembic/versions/0011_agent_config_record.py` | `agent_config`（`UNIQUE(企业, code)`，`mode` CHECK 两值，`tools`/`chain` 都是 JSONB）、`agent_exec_record`（`steps` JSONB）；**34 → 36 张** |
| 固定链 | `app/services/agent_build.py` `run_config()` | 按 `chain` 顺序跑，参数写死在库里；**失败就停**，没有分支/环 → 不是 DAG，也不需要节点表 |
| 工具边界 | `app/ai/scenes.py` 的 `Scene.AGENT_BUILD` | 白名单＝4 个只读工具，**草稿工具不在里面**（建单必须走人工确认协议）；执行统一过 `registry.invoke()`，库里手改也变不成写入通道 |
| 与助手的区别 | — | 助手：模型自己挑工具；搭建页：**人在页面上勾**，模型只写最后那段话（`gateway.chat` 不传 tools） |
| 事务边界 | 同 `services/agent.py` | 事务 A 落 running 记录 → commit → 只读跑工具 → commit 放读事务 → 无事务调模型 → 事务 B 回写 |
| 前端 | `views/Agent/Builder.vue` + `Simple.vue` / `Advanced.vue` / `Records.vue` | 一个共享实现 + 两个薄壳三个路由（**同一组件不挂两条路由**：模板不按 path 加 key，实例复用会把抽屉和分页串过去） |
| 测试 | `tests/test_agent_build.py` | 新增 **15 条**（白名单 / 草稿工具进不了链 / 空链与空工具 / 编码重复 / 三步全跑通 / 停用不能跑 / 无权限那步失败并标 failed / 三码分开） |
| 真机证据 | `docs/evidence/phase4/` | `agent-simple-run.png`（2 步）/ `agent-advanced-run.png`（3 步，含「低于安全线 2 个物料」）/ `agent-records.png`（两条记录 + 降级标记） |

## 已完成（期四 4C-1 · 库存预警台账 / 问答历史）

| 组件 | 位置 | 要点 |
|---|---|---|
| 建表 | `alembic/versions/0012_stock_warn_kb_history.py` | `inv_stock_warn`（部分唯一索引 `WHERE status='open'`）、`kb_chat_history`（`rejected` CHECK）；**36 → 38 张** |
| 预警台账 | `app/services/stock_warn.py` | 阈值 = `md_item.safety_stock × sys_config.stock.warn_ratio`；扫描幂等（created/updated/closed），恢复自动收口、历史行不删；**没有第二张规则表** |
| 同口径 | `GET /inv/low-stock` | 也改成「安全库存 × 系数」，与台账集合一致（两个页面不能各说各的）；`biz_risk` 的库存风险项不动（3C 已验证） |
| 问答历史 | `app/services/kb_history.py` | **拒答也记**（`rejected/reason/hit_count`）；`hits` 只存 id/标题/章节/分数，不存原文；只看自己的（`user_id` 进 WHERE） |
| 页面 | `views/Inventory/Warns.vue`（新路由 `/inventory/warns`）、`views/Kb/Ask.vue` 加「我的提问记录」抽屉 | 预警页有「扫一次」按钮；历史抽屉点一条把问题填回输入框 |
| 测试 | `tests/test_stock_warn.py`（6）+ `tests/test_kb_history.py`（4） | 幂等 / 系数改阈值 / 自动收口 / 同口径 / 两处 403 / 审计 / 拒答也记 / 只给本人 |
| 真机证据 | `docs/evidence/phase4/` | `stock-warns.png`（IT-002 90/100、IT-003 45/50，缺口 10 / 5）、`kb-history.png`（已回答 · 依据 2 条 · 16765 ms） |
| **故意不做** | `kb_doc_version` | 版本历史已是 `kb_document` 的 `title + version` 行（`/versions`、`/restore` 在用）；再建一张就是同一事实两份存储 → 表数目标 39 实际 38，见 D-020.1 |

## 已完成（期四 4C-2 · 消息中心 / 批量导入导出）

| 组件 | 位置 | 要点 |
|---|---|---|
| 消息中心页 | `views/Notice/Index.vue`（新路由 `/notice/index`，`hidden`） | 未读 / 全部 tab、分页、全部已读、**点开即已读** + 抽屉全文、「去看关联单据」按 `biz_type` 跳（**先查菜单码**，没权限置灰）；**不挂菜单码**，侧栏不出现 |
| 铃铛 | `components/NoticeBell/src/NoticeBell.vue` | 面板加「查看全部」；读完发 `eaw:notice-read` 事件让角标**立刻**刷新，不等 60 秒轮询 |
| 导入导出接口 | `app/api/v1/data_io.py`（前缀 `/io`）+ `services/data_io.py` + `schemas/data_io.py` | `GET /io/templates/{kind}` / `POST /io/imports/{kind}` / `GET /io/exports/{kind}`，`kind=customer\|item`；**无新表、无迁移** |
| 列定义 | `services/data_io.py` 的 `COLUMNS` | **一份列定义三处用**（模板 / 解析 / 导出表头）→ 导出列 = 模板列，"导出改完再导入"是同一条路 |
| 编码 / 尺寸 | 同上 | `utf-8-sig` → `gb18030` 回退（中文 Windows 的 Excel 默认 GBK）；≤ 1 MB、≤ 2000 行，超了 400 |
| 公式注入 | 同上 | 导出给 `=`/`+`/`-`/`@` 开头的单元格前缀 `'`，导入时剥掉——round-trip 不失真 |
| 失败策略 | 同上 | **整批全有或全无**；错误回「行号 + 列 + 原因」，前 50 条（真实条数在 `error_count`） |
| 权限 | `data_io.py` 的 `KIND_MENU` | 客户跟 `crm:customer`、物料跟 `md:item`（**不新开码**）；前端按钮用 `hasMenu()` 显隐，避免"点下去 403" |
| 前端组件 | `components/DataIO/src/DataIO.vue` | 下载模板 / 导入（错误表在弹窗里，不靠 3 秒 Toast）/ 导出；挂在客户列表页与库存页 |
| 测试 | `tests/test_data_io.py` | **16 条**：模板 BOM 与表头 / 缺列多列与冻结列 / 干净文件入库且归属当前人 / 错行整批不写 / 缺必填 / 文件内与库内重复编码 / 导出跟随筛选 / 公式 round-trip / GBK / 超尺寸 / 两域权限 / 审计 |
| 真机证据 | `docs/evidence/phase4/` | `notice-bell-panel.png` / `notice-center.png` / `notice-detail.png` / `notice-read-all.png` / `import-dialog.png` / `import-customers.png`；**导入结果表格没截到**——浏览器工具驱动不了 OS 原生选文件框（见 AGENTS §5 #18），接口行为用 `.scratch/io_probe.py` 打同一接口验证，输出抄在 `phase4.md` |

## 已完成（期四 4D · 加固与交付）

| 组件 | 位置 | 要点 |
|---|---|---|
| 附件护栏 | `app/kb/parsing.py` + `tests/test_kb_guard.py`（7 条） | 先按 magic bytes 认"真实是什么"再交给解析器；docx（=ZIP）加条目数/解压总量/压缩比闸门 + 必须有 `word/document.xml`；pdf 页数 ≤300。**卷备份不适用**：只存解析后的文本，原始文件不落盘 |
| 依赖扫描 | `pip-audit` / `pnpm audit --prod` | 后端 pytest 8.4.2 → 9.2.0（PYSEC-2026-1845）；前端 9 条 → **3 条 moderate**（vue 3.5.46、vue-i18n 11.4.24）；不修 echarts / element-plus / i18next，理由见 D-024 |
| 401 雪崩 | `frontend/src/axios/service.ts` | 401 → logout → logout 又 401 的无限递归（实测一秒上千次）；加"正在跳登录"闸门 + 登录/退出接口的 401 不触发登出 |
| CSRF 前缀 | `frontend/src/axios/config.ts` | 两个 Cookie 名都认（`eaw_csrf` / `__Host-eaw_csrf`），否则上 HTTPS 后所有写请求 403 |
| 演示机 http | `app/core/config.py` 的 `EAW_INSECURE_HTTP` | prod 跑 http 时必须同时去掉 `__Host-` 前缀与 Secure；`.env.example` 默认开、写清何时关 |
| 三容器 | `deploy/docker-compose.yml` + 两个 Dockerfile + `nginx.conf` | db/api/web；库与 api 只绑 `127.0.0.1`；api 只装运行期依赖（不含 embed extra），CMD 里 `alembic upgrade head`；nginx 同源反代，**`Host $http_host`**、`index.html` no-cache |
| 运维脚本 | `deploy/bootstrap.sh` / `smoke.sh` / `bench.sh` | 生成 .env（随机口令密钥）→ 起栈；自检五项 + 内存；冷启动/内存/问答实测 |
| E2E | `frontend/e2e/purchase-chain.spec.ts` + `playwright.config.ts` | 登录 → 建申请 → 提交 → 审批 → 收货 → 回列表确认；本地 15.4 s、部署环境 12.0 s；**不进 CI**（D-022） |
| 部署 | <http://120.24.67.82:8080> | 2 vCPU / **1.575 GiB** / 40 GB；冷启动 **18 s**、稳态内存 **≈97 MiB**、问答 171 ms |
| README | `README.md` | 重写：定位 / 截图 / 一条命令 / **实测数据** / **已知限制**（含不修的依赖与服务器拒答口径） |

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
| 演示账号 | `admin` / `buyer01` / `sales01` / `wh01`，口令 `testtest`（2026-12-17 起；手机号 / 邮箱见 `docs/phases/phase6.md`） |
| 种子数据 | 4 部门 / 4 角色 / 4 账号 / 3 供应商 / 8 物料（2 低库存）/ 2 历史单 / 5 流水 / 2 应付（1 逾期）/ **4 客户（2 私海 2 公海）** / **1 张已确认销售单** / **1 张待完工工单** / **sales01 合伙人配置 + 2 条分利规则** / **2 个智能体任务** |
| Python | uv 托管 3.12.13（PATH 上的 `python` 是 3.13.9，**别用它**） |
| 测试 | `uv run pytest`（**365 条**）；`uv run pytest -m "not db"` 不连库、秒级；**用例不读开发者 `.env`**（conftest 里压回默认值） |
| 重灌脚本 | `backend/scripts/reset_demo.py`（清 38 张表 + 5 序列 + 种子）、`backend/scripts/kb_reseed.py`（知识库，要后端在跑）；探针在 `backend/scripts/probe_kb_*.py`，临时脚本在 `backend/.scratch/`（**不进 Git**） |
| 提交 | `main` 与 origin（GitHub）+ gitee（镜像）三方同步；tag `phase2` / `phase3` / `phase4` / `phase4-1` / `phase6` 都已推 |
| 本机端口 | 后端 8000、**前端 3730**（2026-12-02 重启后 Windows 把 4000 划进了 Hyper-V 保留段，见 `AGENTS.md` §5 #27；根治用管理员 `net stop/start winnat` 后可回 4000） |
| 本机服务 | 后端 = 后台 job `pwsh-a6352e093dd84134`（`uvicorn --port 8000`，**没开 `--reload`**）；前端 Vite = job `pwsh-59e739bebdd540d3`（3730）。重启电脑后两个都要重开 |
| `.env` 现状 | `backend/.env` 与 `repo/deploy/.env` 都填了 DeepSeek + 百炼两串 key（用户提供，**不进 Git**）；两份都设成 `remote` 档 + 本地/云端模型名分开；服务器 `~/eaw/deploy/.env` 同样已配好（key 也填了） |
| 数据现状 | dev + 服务器均已重灌到 **D-040 种子**：4 账号带手机号 / 邮箱、口令 `testtest`、头像为纯黑 `avatar-solid.png`；6 篇文档 / 42 块，全部 `remote:qwen3.7-text-embedding-flash` 已向量化。两边各另留 **1 张已批准未收货的 `PR-20261217-0003`**（buyer01 提的 SUP-001 / IT-001 × 3，给 wh01 点收货），其余为种子（服务器 `sys_config` 留 1 条 is_secret 配置） |
| 已知小问题 | 见 `docs/phases/phase6.md` 的「还没改」与 `candidates.md`：个人中心保存 / 改密仍占位、头像上传未做、锁屏写死「Archer」；`sales01` 合伙人页 403 与 `wh01` 收货页 403 / 空白**已修** |
| 已知坑 | `AGENTS.md` §5（环境 **29** 条）+ **§6（我自己反复犯的 11 条）**，都踩过 |
| 部署 | <http://120.24.67.82:8080>（三容器，`ssh aliyun` 可直连，仓库在 `~/eaw`）。**2026-12-17 已上线期六（D-040~D-042，`45092a3`）**：本地 build 镜像（api 457 MB / web 77.9 MB）→ 服务器 load → api/web force recreate；三容器 healthy，`0013`；服务器已 `reset_demo --yes --force` + `kb_reseed`（6 篇 42 块），`deploy/smoke.sh` 五项全过；部署前备份 `/root/eaw-before-phase6.sql`（747K）。向量档 `remote`（`qwen3.7-text-embedding-flash`），精排沿用向量 key；线上验证见 `phase6.md`「上线」。 |
