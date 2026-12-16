# AGENTS.md — enterprise-ai-workbench

> 执行会话的入口。**每次新会话开始或上下文压缩后，先读本文件**，再读 `STATUS.md` 与 `docs/phases/` 下当前阶段文件。
> 本文件放行为约束与红线；施工内容在 `docs/plan.md`；进度在 `STATUS.md`；改动理由在 `docs/plan-changes.md`。

## §0 上下文恢复清单（压缩后按序读）

1. 本文件（`AGENTS.md`）—— 红线 + 环境坑（§5）+ **我自己的坑（§6，开工先扫）**
2. `STATUS.md` —— 现在在哪、下一步、卡点
3. `docs/plan.md` §1（定位与边界）、§12（技术决定记录）
4. `docs/phases/phaseN.md` —— 当前阶段（**`phase4-1.md` 已封口**：A~E 五块 + 上线 + 门槛全清；
   `phase4.md` 也封口。**期五展示包由用户自己做**，不在仓库范围；**当前是 `phase6.md`**（2026-12-17
   试用反馈：演示数据与个人中心回显已提交；两条权限 403 已修好并获用户验收，提交 / CI / 上线收尾见 `STATUS.md`）；红线之外的内容以 `STATUS.md` 为准
5. 需要查参照项目时读 `..\ref\fyqy-ai-agent\`，**不要凭记忆推断它有什么**

## §1 红线（违反即返工）

### 范围与决策

1. **不重开已定案**。技术选型、业务边界、表结构已定死，见 `docs/plan.md` §12。讨论阶段已结束。
2. **范围级改动必须先问用户**：新增表／页面／接口、把 AI 工具扩到 `write` 档、引入 DAG、做多租户切换、加移动端、更换主要技术栈。
3. 实现级改动（文件布局、写法、补丁版本、测试 fixture）可以自己定，但**先记录原因再实施**（写 `plan-changes.md`）。
4. **验收目标不是页数、表数、工具数**。验收顺序永远是：先"正确的人工业务链" → 再"受控的 AI 写路径" → 最后才扩功能覆盖。

### 参照项目

5. `ref\fyqy-ai-agent\` 是**只读参照**，永不修改。它是产品形态基准，**不是代码来源**。
6. **不复制它的代码**。可以借鉴产品形态、交互、信息架构；实现独立设计。逐表对照只作"功能覆盖核对"，不作实现规格。
7. 参照项目自身有缺陷（DAG 是空壳、无财务表、无审批表、0 单测），**不要照抄这些**。

### AI 层红线（本项目核心）

8. **AI 永不直写业务表**。所有 AI 产出只能落 `ai_draft`。
9. **AI 永不删除任何数据**，**永不审批**。审批、收货、付款只能由人工业务 API 执行。
10. ToolPolicy 由**服务端 registry** 决定，不接受模型指定。`write` 档在代码里 `raise`。
11. **不接受客户端回传的 payload / diff**。客户端只提交 `draft_id + version + idempotency_key`。
12. **LLM 调用不得放在数据库事务内。**

### 密钥与数据

13. 密码、密钥、Token 不进聊天、不进 Git、不进文档。
14. `archive\` 下是只读冻结件，**永不修改、永不删除**。
15. 数据库迁移必须可回滚，`upgrade head` 与 `downgrade` 都要在 CI 跑。

### 仓库

16. **不擅自创建远程仓库、不擅自 push**。GitHub 仓库由用户决定。
17. `.env`、`*.key`、`data/`、`node_modules/`、`.venv/` 永不进 Git。

## §2 文档纪律

| 文件 | 规则 |
|---|---|
| `docs/plan.md` | **唯一施工基线**。改动**原地替换**，不追加旧文。 |
| `docs/plan-changes.md` | **只追加**，不改写历史。每条必须能还原被替换段落：改的段落 / 之前 / 现在。单条超 40 行改用 `archive/plan-YYYYMMDD-HHmm.md` 快照。 |
| `STATUS.md` | **滚动覆盖**，不追加历史。目标 10 秒读完。 |
| `docs/phases/phaseN.md` | 阶段**结束即封口**，不再追加；新内容进下一期。 |
| `docs/candidates.md` | 未定想法，**不是承诺**。 |

## §3 提交规范

- Conventional Commits：`feat:` / `fix:` / `docs:` / `refactor:` / `test:` / `chore:`
- 一个 commit 一件事；提交信息用中文描述"做了什么"，不写"update"
- 期结束打 tag：`phase1`、`phase2` …

## §4 环境事实

| 项 | 值 |
|---|---|
| 项目根 | `E:\projects\enterprise-ai-workbench` |
| Git 仓库 | `repo\`；远程 <https://github.com/ColdZeda/enterprise-ai-workbench>（public，`main`） |
| 远程推送 | 两个远端：`origin` = GitHub（主），`gitee` = Gitee 镜像。**推送要两个都推**：`git push origin main; git push gitee main`。upstream 必须是 `origin/main`——`git push -u gitee main` 会把 upstream 改到 gitee，之后 `git push` 就推错地方（踩过）。凭据在 Windows 凭据管理器（**不要把 token 写进仓库或聊天**） |
| CI | `.github/workflows/ci.yml`；GitHub Actions，两个 job：`backend`（含 `pgvector/pgvector:pg16` service）+ `frontend`（pnpm `--frozen-lockfile` → `ts:check` → `build`） |
| Node | 24 LTS（`node -v` = v24.x）；包管理器 **pnpm 9.15.9**（`packageManager` 里锁 9.15.3） |
| 前端 | `frontend\`；模板 `vue-element-plus-admin` **v2.10.0 / commit `a65b3f5`**（**锁 commit，不跟 main**，main 已跳到 3.1.0 新栈）。`pnpm dev` → 4000，`/api` 代理到 8000 |
| 前端校验 | `pnpm ts:check`（vue-tsc）与 `pnpm build`；ESLint 由 vite 插件跑，只警告不拦构建 |
| Python | 3.12，由 uv 托管（`uv python install 3.12`）。**PATH 上的 `python` 是 3.13，别用它跑本项目** |
| 依赖 | `uv sync`；本次安装用过镜像 `pypi.tuna.tsinghua.edu.cn`；前端 npm 镜像 `registry.npmmirror.com` |
| 数据库 | PostgreSQL 16 + pgvector（**无 SQLite**）；容器 `eaw-db`，5432，卷 `eaw-pgdata` |
| Docker 镜像 | Hub 直连会失败（`unexpected media type text/html`），走 `docker.m.daocloud.io` 拉后 `docker tag` |
| 测试 | `uv run pytest`（**365** passed，约 5 分钟；`-m "not db"` 不连库。**用例一律不读开发者 `.env`**，见 §6 #11） |
| 表数口径 | 文档里写"张表"**一律指业务表**（不含 `alembic_version`）。现状 **38 张**；plan §3.1 目标 39 张，差的 `kb_doc_version` **决定不做**（见 `plan-changes.md` D-020.1） |
| 菜单码 | **30 个**（`app/core/menus.py` 的 `ALL_MENU_CODES`）；新增页面必须先加码 |
| 服务 | **已部署**：阿里云 2 vCPU / **1.575 GiB** / 40 GB，<http://120.24.67.82:8080>（三容器，见 `deploy/`）。`ssh aliyun` 可直连；仓库解压在 `~/eaw`。与 commerce-core 二选一 |

演示账号：`admin` / `buyer01` / `sales01` / `wh01`，口令 `testtest`（2026-12-17 起；手机号 / 邮箱见 `docs/phases/phase6.md`）。

## §5 环境陷阱（都踩过，别再踩）

| # | 现象 | 做法 |
|---|---|---|
| 1 | 配置文件含中文就崩（`UnicodeDecodeError: gbk`） | `alembic.ini` / `.env` 等**被外部工具读取**的配置一律纯 ASCII |
| 2 | 用 shell 改源码后中文变乱码、字节丢失 | **源码只用结构化编辑工具改**；shell 只做只读检查与文件移动 |
| 3 | `TRUNCATE enterprise CASCADE` 清不干净业务表 | `enterprise_id` 是普通列无外键；测试夹具显式列 **38** 张表（`tests/conftest.py` 的 `_ALL_TABLES`，**加表要同步，否则下一个用例会被上一个用例的数据打翻**） |
| 4 | PowerShell 发中文 JSON body 变 ANSI 乱码 | 冒烟脚本用 Python + httpx（放 `backend/.scratch/`），不用 PowerShell |
| 5 | `Decimal` 直接进 JSONB 会炸 | 台账写入前过 `ai/ledger.jsonable()` |
| 6 | Vite dev server 报 `EBUSY ... .index.ts.<rand>.tmpdir` 后进程直接退出 | 编辑器原子写在 `src/` 留临时目录，Windows 上被监听就崩；`vite.config.ts` 的 `server.watch.ignored` 已挡，仍崩就重启 `pnpm dev` |
| 7 | 前端请求全 404，页面只是空卡片 | 后端前缀是 `/api/v1` + `/inv` `/fin` `/md` `/purchase` `/org` `/kb` `/crm` `/so` `/prod` `/partner` `/risk` `/agent` `/notice` `/assistant` `/io`，**不是** `/inventory`、`/finance` |
| 8 | 写请求 403 `CSRF_REJECTED` | `changeOrigin` 只改 Host 不改 Origin；换前端端口要同步 `dev_origins`（后端 `config.py`） |
| 9 | 本地全绿、CI 报 `Cannot find module './data/...'` | 根 `.gitignore` 的 `data/` 忽略**任何层级**的 `data` 目录，会把源码一起吞掉；新建目录别叫 `data`，确需保留就加白名单（见 D-008.8） |
| 10 | 改了 `package.json` 依赖但 CI 挂 | 提交前跑一次 `pnpm install` 让 `pnpm-lock.yaml` 同步；CI 用 `--frozen-lockfile` |
| 11 | 后端数据变了，前端页面还是空的 / 旧的 | 模板 Layout 用 `<keep-alive>` 缓存路由组件，切回来**不会重跑 `onMounted`**；验证数据先 `location.reload()`，或导航到带不同 query 的 URL 强制整页加载 |
| 12 | 枚举文案显示成原始码（`partially_paid` / `in`） | 状态机枚举**以模型/迁移里的 CHECK 约束为准**，`partial` vs `partially_paid` 这种错一天犯过两次 |
| 13 | 跑完 `pytest`，页面数据全没了、知识库 0 篇 | **测试与 dev 共用一个库**，夹具会 TRUNCATE 业务表。⚠️ **`app.seed` 不是重置脚本**：残留单据/库存它修不掉（`_seed_sales_order` 见"已有订单"还会跳过）。干净重灌两条命令：`uv run python scripts/reset_demo.py --yes`（清 **38** 张表 + **5** 序列 + 灌种子）+ `uv run python scripts/kb_reseed.py`（知识库 6 篇，**要后端在跑**）。两个脚本都自带 `sys.path` 修正，不用设 PYTHONPATH |
| 14 | 改了后端代码，接口行为还是旧的（指纹没变、拒答逻辑没变） | dev 的 uvicorn **没开 `--reload`**，进程里跑的是启动那一刻的代码。改完 `app/` 要重启后端，再用 `.scratch/kb_probe_ask.py` 验一次；否则会以为改动没生效 |
| 15 | 本地 `ruff check app tests` 全过，CI 报 `ruff lint` 红 | **CI 查的是整个 `backend/`（`ruff check .` / `ruff format --check .`），含 `scripts/` 与 `alembic/`**；只查 `app tests` 会漏。本地门禁必须与 `ci.yml` 一字不差：`ruff check .` + `ruff format --check .` |
| 16 | 前端列表页整页空白，后端日志里却是别的接口 422 | **所有列表接口的 `page_size` 上限都是 100**（`Query(ge=1, le=100)`），前端传 200 直接 422。更坑的是它会把 `onMounted` 里 `await loadXxx()` 打断，**主列表跟着不加载**。做法：`page_size` 一律 ≤100；`onMounted` 里多个请求用 `Promise.allSettled`，别让次要下拉拖死主内容 |
| 17 | 查 CI 状态，`/actions/runs` 列表与 `/commits/{sha}/check-runs` 报 `in_progress`，其实早就绿了（或反过来） | 这两个端点会命中缓存，**别用它们下结论**。定论要看 `/actions/runs/{run_id}`（单个运行）或 `/actions/runs/{run_id}/jobs`（含每 job 的 `started_at`/`completed_at`）。4A/4B/4C 三次都遇到同一个假 `in_progress`，白等过两轮 |
| 18 | 想在浏览器里点「导入」传个 CSV 验证界面，怎么都传不进去 | **浏览器工具驱动不了 OS 原生选文件框**：`input[type=file]` 是隐藏元素，Playwright 的 `fill` 直接报 `element is not visible`；点拖拽区只会弹系统对话框，工具无从应答。能截的只有"弹窗打开 + 规则说明"；接口行为改用 `backend/.scratch/io_probe.py` 打同一接口验证，并在证据表里**写明哪一项没截到**，不伪造成功（4C-2 就是这么记的）。**另外**：`ElMessage` 的 toast 只活 3 秒，**一次工具调用往返就耗光了**，截图几乎永远抓不到——要看提示文案就在点之前装一个 `MutationObserver` 记 DOM 文本，把原文抄进证据表（期四补丁 C 就是这么做的） |
| 19 | E2E 里 `click` 一直超时，可按钮明明在屏幕上 | 两种"看不见"：① 表格 `fixed="right"` 列会渲染两份，role 查询先命中**隐藏副本**；② 抽屉/弹窗打开时其余区域带 `aria-hidden`，`getByRole` 按可访问性树过滤。做法：一律 `locator('button:visible', { hasText: ... })`。**另外**提交/审批/收货都先弹 `ElMessageBox` 确认框，不点它操作根本没发出去、界面还不报错 |
| 20 | 部署后浏览器点登录"没反应"：后端日志 200，前端停在登录页 | 两个坑叠一起：① nginx 用 `proxy_set_header Host $host` 会**丢掉端口**，后端 CSRF 同源校验拿它拼 `http://ip:port` 跟浏览器 `Origin` 比 → 所有写请求 403「请求来源不被允许」；改用 `$http_host`。② `index.html` 被浏览器缓存 → 去请求上一版已删除的 chunk（空白页 + 控制台 404）；`location /` 必须 `Cache-Control: no-cache`，`/assets/` 才长缓存 |
| 21 | `uv sync` 之后本地知识库问答全挂（`numpy ... found=None`、torch 没了） | `uv sync` **不带 `--extra embed`** 会把 sentence-transformers / torch / transformers 卸掉，还会把 numpy 换成不匹配的版本。改完依赖固定跑 `uv sync --extra embed`；真坏了 `uv pip install --reinstall numpy`。另外 `uv sync` 会被**正在运行的后端**锁住 numpy.dll，先停后端再同步 |
| 22 | `pnpm audit` 报 `ERR_PNPM_AUDIT_ENDPOINT_NOT_EXISTS` | npmmirror **没有** audit 端点。审计必须指定官方源：`pnpm audit --prod --registry https://registry.npmjs.org`（只影响这一次调用，不改全局配置） |
| 23 | 往 `deploy/.env` 里填了新变量，容器里 `env` 却看不到 | compose 的 `environment:` 是**白名单**：没列出来的变量不会进容器，**也不报错**。4D 之前 api 只转发了 4 个变量，`EAW_EMBED_BASE_URL` / `EAW_RERANK_*` 一直是"填了没生效"。修法：api 服务加 `env_file: .env`，只把需要覆盖的（如 `EAW_DATABASE_URL` 指向 `db`）留在 `environment:` |
| 24 | 在页面/配置里把 provider 切了，行为没变，重启后又好了 | `get_embedder` / `get_reranker` 都是 `@lru_cache`。改配置后必须 `cache_clear()`，否则进程里跑的仍是启动那一刻的实例（与 §5 #14 "uvicorn 没开 --reload" 是同一类问题） |
| 25 | 下拉框明明选了「跟随 .env」，页面上却显示灰色的「请选择」 | **Element Plus 把空字符串 `''` 当成"没选"**，`el-select` 的 `modelValue=''` 就渲染 placeholder，`<el-option value="">` 永远选不上。做法：**UI 里用哨兵值**（如 `env`）表达"不覆盖"，提交时再转回 `''`；`page_value` 这类"原始页面值"要单独回传，别让 `choice`（可能是降级后的值）兼作回显 |
| 26 | 迁移一跑就报 `constraint "...ck_kb_document_ck_kb_document_..." does not exist` | 模型里定义了命名约定（`ck_%(table_name)s_%(constraint_name)s`）时，`op.drop_constraint` / `op.create_check_constraint` 收到**裸名会再加一次前缀**。做法：改 CHECK 约束一律 `op.f("ck_<表>_<名>")` 包一层；`op.f` 标记"这个名字已经定稿"。改完**立刻跑 `alembic upgrade head` → `downgrade -1` → `upgrade head`** 三遍（期四补丁 C 的 0013 就是这么验的） |
| 27 | 重启电脑后 `pnpm dev` 报 `EACCES: permission denied 0.0.0.0:4000` | **Windows 把 4000 划进了 Hyper-V 保留端口段**（`netsh interface ipv4 show excludedportrange protocol=tcp` 能看到 3955-4054）。做法：① 临时——`pnpm dev --port 3730`，并把该 Origin 加进 `backend/.env` 的 `EAW_DEV_ORIGINS`（否则登录 403，见 §5 #8）；② 根治——**管理员**终端 `net stop winnat` + `net start winnat`，再删掉那两行 3730 |
| 28 | `docker compose build api web` 报 `required variable EAW_SECRET_KEY is missing a value`，可本机只想建镜像 | compose **构建时也会插值整个文件**（哪怕只建一个服务），`environment:` 里带 `:?` 的变量缺一个就 fail。本机 `deploy/.env` 原来只有 4 行（只为起 db），所以构建必挂。做法：把 `EAW_APP_ENV` / `EAW_SECRET_KEY` / 端口补进本机 `deploy/.env`（**构建不读真值**）；急用时 `$env:EAW_SECRET_KEY='dummy'; docker compose build …` 也能过 |
| 29 | `git push origin main` 一直 `Recv failure: Connection was reset` / `Failed to connect to github.com port 443`，可 `Test-NetConnection github.com -Port 443` 是通的，浏览器也能上 GitHub（2026-12-02 挂了 20 分钟，连试 8 次全红） | **git 不走系统代理**。用户开了代理也没用，要显式给：`git -c http.proxy=socks5h://127.0.0.1:10808 push origin main`（本机 xray 的 socks 口是 **10808**，没有 http 口；`gitee` 不要带这个参数，带了反而慢/超时）。注意 PowerShell 里 git 往 stderr 打进度会被当成 `NativeCommandError`、退出码 1——**看输出里的 `xxx..yyy main -> main` 判断成功**，别只看退出码 |

## §6 我反复犯的错（记事本，开工先扫一眼）

> §5 是"环境坑"，这一节是**我自己的坑**。列进来的都是犯过两次以上的，
> 或者犯一次就造成实际损失的。**新犯一次同类错误就往这里加一条，不要只在聊天里自我批评。**

| # | 我的坏习惯 | 具体怎么翻车的 | 硬性做法（不靠自觉） |
|---|---|---|---|
| 1 | **凭语感猜枚举 / 常量名** | 流水类型写成 `receipt_in`（实际 `in`）；应付状态写成 `partial`（实际 `partially_paid`）。**同一天两次**，都表现为页面上直接显示原始状态码 | 写任何状态/类型映射前，先打开模型或迁移文件看 `CHECK (...)`，**照抄**；前端映射表的键必须能在后端搜到原字符串 |
| 2 | **凭印象写接口路径与前缀** | 写成 `/inventory/low-stock`、`/finance/payables`，实际是 `/inv`、`/fin`；结果页面全是空卡片、404 被 `catch` 吞掉 | 写 `src/api/*` 之前先 `grep '@router.'` 或读 `app/api/v1/router.py` 的 `include_router` 前缀，不靠记忆 |
| 3 | **没核实就报数字** | 文档里写"70 passed"实际 79；说"CI 五次绿"其实没查过 | 报数字前跑一遍或在最近一次输出里确认；一时没跑就说"未核实"，不要给一个像真的的数 |
| 4 | **用 shell 改源码 / 文档** | ① `Get-Content -Raw \| Set-Content -Encoding utf8` 把两个 `.py` 的中文压成 GBK，文件报废；② 2026-12-01 **同一个错又犯一次**：想批量把"207 passed"改成"208"，对 `AGENTS.md` / `STATUS.md` 用了同样的管道，两个文件立刻变乱码，只能 `git checkout` 回滚重做 | **任何含中文的文件只用编辑工具改**（`write` / `edit`）。批量替换的诱惑再大也不碰 shell；真要大改就接受多几次编辑调用。回滚命令：`git checkout -- <file>` |
| 5 | **编译过就当"能用"** | ① `ts:check` + `build` 都绿，但页面仍 404 / 空白 / 显示旧数据（keep-alive）；② 2026-12-01 **3C 一次踩到三处**：`page_size=200` 打 422 把整页列表拖成空白、铃铛面板用 `@update:visible` 根本不触发（列表请求一次没发出）、`ElMessageBox` 里的 `**加粗**` 原样显示星号——三样测试和 `ts:check` 全拦不住 | 新增页面**必须在真实浏览器点一遍**，并对着后端访问日志确认请求真的发出去了；渲染文案里不许出现 markdown 记号（`**` / `_`），`ElMessageBox` 与 HTML 都不认 |
| 6 | **任务勾得太早** | 阶段清单里先打勾，证据后补，补的时候才发现没跑 | 勾一个任务之前先有"命令输出或截图"；没有就先写"待验证" |
| 7 | **把长会话里的记忆当事实** | 改过的端口/路径/配置按旧印象写，返工 | 关键事实以文件为准：**先读再改**，尤其是"这个我改过"的东西 |
| 8 | **只有正面路径的自测** | 点了成功路径就算过，失败分支（409/403/超额）靠测试兜着才发现交互不对 | 每个新页面至少手动点一次失败路径，看提示是否人话、状态是否回到真实值 |
| 9 | **拿比 CI 松的命令当门禁** | ① 本地跑 `ruff check app tests` 就宣布"门禁过了"，CI 跑的是 `ruff check .`——`scripts/` 里 4 个问题（I001/UP009/F841）从未被发现。CI 从 `37e0b74` 起连红 **10 次**，我却在 STATUS 里写"双 job 全绿"。② 2026-12-02 **同一天两次**：跑过门禁之后又改了同一个文件（一次删了个 import、一次新建了测试文件），提交时没重跑，CI 分别红在 `ruff lint` 与 `ruff format 检查` | 提交前把 `ci.yml` 里的命令**原样抄**下来跑一遍；门禁命令不许自己缩范围，要改就改 `ci.yml` 并同步文档。**顺序也重要：最后一行代码写完之后再跑，别在"准备写文档"的时候跑**——文档改得再多也不影响 eslint/ruff，但代码会 |
| 10 | **加新表只改模型和迁移，忘了另外两处** | 4A 加 `sys_config` / `sys_oper_log` 时忘了在 `app/models/__init__.py` import：结果 `Base.metadata` 里没有这两张表 → `reset_demo.py` 只打印"清空 32 张表"（实际已 34 张），`sys_config` 的旧行留在了库里；`tests/conftest.py` 的 `_ALL_TABLES` 若也漏，就是"上一个用例的数据打翻下一个用例"（§5 #3 那个老坑） | 加表**固定三处一起改**：① 模型文件 ② `app/models/__init__.py` 的 import + `__all__` ③ `tests/conftest.py` 的 `_ALL_TABLES`。改完立刻跑一次 `reset_demo.py --yes`，**看它打印的张数对不对** —— 那是唯一能在 10 秒内验到"三处都同步了"的手段 |
| 11 | **用例悄悄依赖本机 `.env`** | 2026-12-02 **一天两次**：① `.env` 一填上真 DeepSeek key，`test_gateway_without_endpoint_degrades` 这类"没有端点所以降级"的用例真的发了请求，一次红 6 条；② 把 `.env` 的档位改成 `remote` 之后，`test_provider_off_marks_document_disabled` 又红——它要的是"没配 provider 时的原因文本"，而 `.env` 让生效档变成 remote 不可用，文案换了。**CI 没有 `.env`，所以这个依赖永远发现不了**，只有本地填了 key 才炸 | 测试里的外部配置**一律显式压回默认值**：`tests/conftest.py` 的 `_no_real_model_endpoints`（autouse）把 AI 三组的端点 / 密钥 / 档位 / 模型都设成 `Settings` 的默认值。以后新增"会读 `.env` 的配置项"，**同步往 `_AI_ENV_DEFAULTS` 里加一行**——不然就是本地和 CI 跑两套行为 |

一旦出现这两种情况，**先停手**：同一类错当天第二次，或者改完没跑验证就往下写。
停手时做的事：跑一遍门禁 → 把这条补进 §5 / §6 → 再继续。
