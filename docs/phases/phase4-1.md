# 期四补丁（phase4-1）：检索档位可切 · 密钥可管 · 组织管理

> 2026-12-02 开题。期四已收官（4A / 4B / 4C / 4D 全部完成、已部署），这一段是**演示前补的三块**：
> 一、模型密钥与检索档位能自己管；二、切档后旧向量的处置；三、组织管理页面（与参照项目对齐）。
>
> 单开一小期的理由：它不是"期四漏做的验收项"，而是一次**对既有决定的显式反转**
> （4A 当时写的是"不做页面改 provider/密钥"），需要留独立的决策记录与门槛，见 `plan-changes.md` D-025。

## 范围（五块，按依赖排序）

### A. 配置落点（先做，其余都依赖它）

- [x] **两份 `.env` 不拆**：`backend/.env`（本地 dev，pydantic 读）与 `deploy/.env`（服务器，compose 读）；
      模型 key 与向量 key 都写在同一份里
- [x] **修一个静默坑**：`docker-compose.yml` 的 api 原来只显式转发 4 个变量
      （`EAW_EMBED_PROVIDER` / `EAW_RERANK_PROVIDER` / `EAW_LLM_*`），
      `EAW_EMBED_BASE_URL` / `EAW_EMBED_API_KEY` / `EAW_RERANK_*` **根本不进容器且不报错**；
      已改成 `env_file: .env`（`EAW_DATABASE_URL` / `EAW_APP_ENV` / `EAW_SECRET_KEY` 仍显式覆盖）
- [x] 两份 `.env.example` 补全 AI 三组变量与取值说明（**变量值纯 ASCII**，可直接照抄；
      注释保留中文——已实测 compose 与 pydantic 都按 UTF-8 读，不再受 `§5 #1` 的 GBK 限制）
- [x] **推到服务器**（2026-12-02 完成，与 B~E 的代码一起上线）：`~/eaw` 是 scp 上去的树、
      **不是 git 仓库**（`git log` 直接报 not a git repository），所以用 `git archive HEAD` 打包传到 `~/`
      就地解开，`deploy/.env` 不在包里、原样保留。
      已核对服务器 `deploy/.env` 的 13 个键（`EAW_INSECURE_HTTP` / `EAW_LOG_LEVEL` / `EAW_BUSINESS_TIMEZONE` /
      `EAW_EMBED_PROVIDER` / `EAW_RERANK_PROVIDER` 都在），原来 `environment:` 里那些默认值一个不缺
      → 切成 `env_file` 后服务器行为不变（上线后 `GET /settings/runtime` 回的就是 `.env` 里的 off/off）。
      ⚠️ 原计划只提"重建 api 镜像"是**漏的**：B / C / E 都改了前端，`eaw-web` 必须一起重建

### B. 检索档位可在页面切换

- [x] `sys_config` 新增三条业务参数：`kb.embed_provider` / `kb.rerank_provider` / `kb.provider_fallback`
      （空 = 不覆盖，用 `.env` 的默认值）；**页面设置覆盖 `.env`**
- [x] 唯一解析点 `app/kb/providers.py`：`页面设置 → .env → 能力检测 → 降级`，
      返回 `(kind, source, reason)`，页面显示"当前生效 + 来源"
- [x] 能力检测**不发外部请求**：local 看依赖是否可导入（`sentence_transformers` / `torch`），
      remote 看 `BASE_URL` + `API_KEY` 是否齐
- [x] 降级规则：选到 local 但本机不可用 → 若 `fallback` 开则退 remote，remote 也没就绪则 off，
      **把"为什么降"写到页面上**
- [x] 切档后必须清 provider 缓存（`get_embedder.cache_clear()` / `get_reranker.cache_clear()`），
      否则"改了不生效、要重启"（`AGENTS.md` §5 #24）——顺带也清 `sys_config` 的 60 秒缓存与能力检测缓存
- [x] `GET /settings/runtime` 扩字段：两组各 `choice / page_value / effective / source / available / ready_reason`，
      加向量统计 `done / stale / failed / pending / unavailable / total`
- [x] `PUT /settings/kb-providers`：`system:config` + 超管；写审计 detail（"向量档 local→remote"）；清缓存

**B 的三条实现口径**（细节见 `plan-changes.md` D-031）：

- `effective` 与原 `Settings` 一起返回（`Effective.settings` 是副本，只换两个 provider 字段），
  调用方照旧 `get_embedder(conf)`，不必知道解析过程；
- 降级时 `source` 记的是 `fallback`（生效值确实来自降级），**用户选的是什么**另给 `page_value`，
  否则下拉框回显会自己改自己的值；
- 「自动回退」**默认开**：能出结果比悄悄降级好，何况原因会写在页面上。

### C. 切档后的旧向量：暂停参与 + 可重灌

- [x] 检索按 **fingerprint 过滤**：只取 `kb_chunk.embedding_model` 与当前指纹一致的块
      （`_recall_by_vector` 一开始就带了这个 `WHERE`，这次补了用例钉住，免得以后被"优化"掉）
- [x] `kb_document.vector_status` 新增第 4 档 **`3 = 未启用`**（CHECK 改 `IN (0,1,2,3)`，迁移 `0013`）；
      ⚠️ 切到 `off` **不把历史 `1 完成` 改成 3**——旧向量还在，切回来同模型可复用；
      `3` 只给"从未向量化过"的文档
- [x] 页面提示："有 N 篇文档的向量与当前档位不一致，已暂停参与检索"（B 的档位卡片里）
- [x] 「**全部重灌向量**」按钮 + `ElMessageBox` 二次确认（写清篇数、每篇耗时、期间检索不到）；
      同步执行，**>20 篇提示分批**（后端上限 50 篇，超了报人话）
- [x] 单篇重灌时状态列显示"重灌中"（`embed_document` 开跑前先把状态置 `0`，页面显示「待向量化」）

**C 的三条实现口径**（细节见 `plan-changes.md` D-032）：

- 档位是 `off` 时「全部重灌」**直接 400 拒绝**，不逐篇把状态刷成"未启用"——那会让人以为重灌成功了；
- 单篇重灌遇到 `off` 但**已有旧向量**时，状态**保持不动**（标成 3 会把"切回来可复用"这条信息抹掉）；
- `3` 只在"入库时就没启用、一块向量都没有"的情况下写。

### D. 模型 / 向量 / 精排密钥可在页面维护

- [x] 三组各一份：`base_url` / `api_key` / `model`（对话、向量、精排），向量维度 `EAW_EMBED_DIM` **只读**
- [x] **加密存库**：`EAW_SECRET_KEY` 经 HKDF 派生 → Fernet 加密；`sys_config` 加一列 `is_secret`（迁移 `0013` 同一条）
- [x] **写-only + 掩码**：页面只回显 `sk-****abcd` 与"已配置 / 未配置"；密钥留空提交 = 保持原值
- [x] 只有 `system:config` + 超管能改；审计只记"更新了 embed_api_key"，不记值
- [x] **连通性测试**接口：用填的 `base_url + key + model` 发一次最小请求
      （对话 1 token / 向量 1 段短文本 / 精排 2 条候选），三条限制：
      只允许 `http(s)`、超时 5 秒且不跟随重定向、拒绝 `169.254.0.0/16`（云元数据）。
      `localhost` 与内网地址**放行**（dev 要连本机 ollama / 内网 vLLM），dev 与 prod 同一套规则
- [x] `reset_demo` **保留 `is_secret=true` 的行**（否则每次灌种子 key 都没了）
- [x] 新增依赖 `cryptography`；换 `EAW_SECRET_KEY` 后旧密文解不开，页面显示"需要重新填写"

**D 的四条实现口径**（细节见 `plan-changes.md` D-033）：

- 页面上的三组值**覆盖 `.env`**，与检索档位同一套优先级；`providers.resolve()` 里先套这一层再做能力检测，
  否则"页面填了 key"会被判成"remote 不可用"；
- 对话模型走 `ai/gateway.py`，它自己开一个短会话读页面值（读完就关，仍在事务外发请求）；
- 通用参数表**服务端就排除** `is_secret` 行，`PUT /settings/configs` 也拒绝写密钥键——
  密文摆在一个可编辑的输入框里，手改一下就再也解不开了；
- `reset_demo` 先快照密钥行、清库后写回，打印"保留 N 条密钥配置"。

### E. 组织管理（与参照项目对齐）

- [x] `views/Org/Users.vue`：员工列表（姓名 / 账号 / 部门 / 角色 / 数据范围 / 状态）+ 新建 / 编辑 +
      重置口令（**管理员输入新口令**，不生成随机回显）+ 启停用 + "是否合伙人"**只读标签**
- [x] `views/Org/Depts.vue`、`views/Org/Roles.vue`：部门列表、角色列表（勾菜单码 + 数据范围）
- [x] 三条路由挂**顶级「组织管理」分组**（`/org/users` `/org/depts` `/org/roles`，排在「设置」之前；
      2026-12-02 用户指出"人员/部门/角色是业务层，不该塞进设置"后挪的，见 D-038）；
      复用已有 `system:dept` / `system:role` / `system:user` 三个码，**不加表、不加码**
- [x] 接口层再加一道 `is_super`：改角色/部门（= 提权）只有超管能做，不依赖"菜单码恰好只有超管有"

**E 的三条实现口径**（细节见 `plan-changes.md` D-034）：

- 写操作**全部**要超管（部门/角色/员工的增删改 + 重置口令）；读仍然只认菜单码，
  否则普通主管连自己部门的人都看不到；
- 只有 `admin` 这个角色锁住菜单码编辑——四个种子角色都是 `is_builtin=true`（意思是"种子自带"），
  按 builtin 全锁的话采购/销售/仓管就再也改不了了；
- 新增一个**只读**接口 `GET /org/menus`（30 个码 + 中文名），给角色页渲染勾选框：
  不在前端硬编码 30 个码，加码时只改后端一处。⚠️ 这条是本期唯一的新增接口，已告知用户。

## 门槛

- [x] **切档真跑一遍**：`off → remote`、`remote → local`（dev）已验，`local 不可用 → 退 remote`
      **在服务器上补验**（那台机器没装 torch）：选 `local` → 生效「云端接口」、来源「自动降级」、
      原因原文「这台机器没装本地向量依赖（sentence-transformers / torch），已按「自动回退」退到 remote」。
      三种都留了"当前生效 + 来源 + 降级原因"的截图；`remote` 档的真问答也跑了（见「上线后补验」）。
- [x] 切档后旧向量**真的不参与检索**（用例断言），重灌后恢复
      —— `test_search_only_uses_matching_fingerprint` 钉住"只认同指纹的块"；「全部重灌」实测 6 篇 31.7 s
- [x] 密钥：加密入库（库里看不到明文）、页面只回显尾号、留空不覆盖、审计不含值
- [x] 连通性测试：正常端点 200（本机最小 HTTP 服务）／`file://`、`169.254.169.254`、连不上 三种被拒
      ⚠️ **"超时"没有单独造场景**，由客户端 5 秒超时保证；真要测就指向一个黑洞地址等 5 秒
- [x] 组织管理三页真机点过：建人、改角色、重置口令、勾菜单码写入
      **停用/启用也补验了**（2026-12-02 05:2x）：停用 `buyer01` → 列表变灰「停用」、按钮变「启用」，
      登录被拒（后端 403「账号已被禁用，请联系管理员」，登录页 toast 原文一致），
      `sales01` 照常能登；启用回来后 `buyer01` 立刻能登（HTTP 200）。证据见下方「二次收尾」。
      **换账号看菜单变化已补验**：超管在角色页给「采购」勾上「库存预警」，`buyer01` 重新登录后
      侧栏「库存」下多了「库存预警」，且菜单收敛到 9 项、数据范围「只看本部门」。
- [x] 门禁六条全绿（`ruff check .` / `format --check .` / `mypy app` / `pytest` / `pnpm ts:check` / `pnpm build`）
- [x] CI 双 job 绿；文档与 STATUS 同步

> 门槛已全部勾齐：三条 ⚠️ 都在 2026-12-02 补完（`local 不可用 → 退 remote` 用服务器那台
> 没装 torch 的机器验；组织管理用 `buyer01` 重登看菜单；「停用/启用」在 05:2x 真点了一遍）。
> 证据见下方「门槛收尾」与「二次收尾」两节。

## 证据

### B · 检索档位可切（`docs/evidence/phase4-1/`）

| 截图 | 说明 |
|---|---|
| `tier-default.png` | 默认：两档都「跟随 .env」→ 生效「本地模型」、来源「环境变量」；向量统计 6 篇全部已向量化，当前指纹 `local:bge-m3`；通用参数表里**已经看不到**那三条（一个值不给两个入口） |
| `tier-embed-off.png` | 向量档切 `off` → 生效「关闭」、来源「页面设置」，统计旁注明「当前档位为 off，历史向量不参与检索」 |
| `tier-rerank-off-answer.png` | 精排档切 `off` 后**真问一句**：问答页显示「未启用精排，本次只列候选、不判拒」——档位确实改了检索行为，不只是改显示 |

三次切档在审计表里留下的原文（`sys_oper_log`，`action=update_kb_provider`，只记档位不记别的）：

```text
向量 local → off（页面设置）
向量 off → local（环境变量）；精排 local → off（页面设置）
精排 off → local（环境变量）
```

### C · 切档后的旧向量（`docs/evidence/phase4-1/`）

| 截图 / 记录 | 说明 |
|---|---|
| `c-documents-reembed-button.png` | 文档管理页多了「全部重灌向量」；6 篇全是「已入库」 |
| `c-reembed-confirm.png` | 二次确认写清三件事：共 6 篇、逐篇串行（本机 6 篇约 30 秒）、**期间旧向量不参与检索** |
| 档位切到 `off` 后再看列表 | 6 篇**仍然是「已入库」**——切档不回改历史 `1`（D-028），旧向量留着，切回来就能用 |
| 档位 `off` 时点「全部重灌」 | 弹窗照常确认后后端 **400**，前端红条原文：「当前向量档是 off（未启用），重灌不会有结果；先到「设置 → 检索档位」切到 local 或 remote」；`sys_oper_log` 记 `POST /kb/documents/reembed-all -> 400` |
| 切回 `local` 再点「全部重灌」 | 绿条原文：「6 篇已全部重灌完成，用时 31.7s」；`kb_document.updated_at` 落在 14:43:42–14:44:05，6 篇状态全部回到 `1` |

> 两条 toast 只活在 DOM 里约 3 秒，浏览器工具的单次调用往返就把它们耗没了——**截图没抓到，
> 上面的原文是用 `MutationObserver` 记录下来的 DOM 文本**，不伪造成功（同 `AGENTS.md` §5 #18 的做法）。
> 400 与 200 两次调用在 `sys_oper_log` 里各有一行，时间对得上。

### D · 密钥可在页面维护（`docs/evidence/phase4-1/`）

| 截图 / 记录 | 说明 |
|---|---|
| `d-ai-secrets.png` | 「模型接入」三组卡片：向量「已就绪」、密钥框只显示 `sk-****abcd（留空不改）`；对话行填了云元数据地址点「测试」，行下红字：**对话模型端点不能指向链路本地地址（169.254.169.254，云元数据服务在该网段）**；下方「参数配置」表里**看不到任何密钥行**（同一张截图就证明了"密文不进通用表格"） |
| 库里 | `ai.embed_api_key` 的值是 `gAAAAABrDucyC5U52WbRoj…`（Fernet 密文），`is_secret=t`；`base_url` / `model` 是明文、`is_secret=f` |
| 换 `EAW_SECRET_KEY` | `decrypt` 返回 `None` → 接口回 `undecryptable=true`，页面黄条提示"有密钥解不开……请重新填写"（用例 `test_swapped_secret_key_marks_undecryptable`） |
| 正常端点 200 | 用例 `test_probe_talks_to_a_real_endpoint` 起了一个本机最小 HTTP 服务，断言请求真的是 `POST /v1/embeddings`、带了 `Authorization: Bearer …`、body 里有模型名，且返回 200 |
| 三种被拒 | `file:///etc/passwd` → "只支持 http / https"；`http://169.254.169.254/...` 与 `http://[::ffff:169.254.169.254]/...` → "不能指向链路本地地址"；连不上（`127.0.0.1:9`）→ "请求失败"。**超时那条没有单独造场景**，由客户端 5 秒超时保证 |
| `reset_demo` 保留密钥 | 先写一条真 key → 跑 `reset_demo.py --yes` → 打印 `保留 1 条密钥配置（is_secret=true，重灌不需要重新填 key）` → 再查接口仍是 `sk-****wxyz` |

### A · 配置落点的证据（无截图，命令输出）

`docker compose --format json` 解析出的 api 容器环境里已经能看到
`EAW_EMBED_BASE_URL` / `EAW_EMBED_API_KEY` / `EAW_RERANK_BASE_URL` / `EAW_RERANK_API_KEY`
（改动之前这四个键**根本不在**容器里，也不报错）。两份 `.env.example` 的变量名逐个对过
`Settings.model_fields`，未知的 0 个。CI 绿：`1659ca4`（run 46655482794）、`1e75c97`（run 46656575917）。

### E · 组织管理三页（`docs/evidence/phase4-1/`）

| 截图 | 说明 |
|---|---|
| `e-org-users.png` | 员工列表：姓名（超管/合伙人标签）/ 账号 / 部门 / 角色 / **数据范围** / 状态；最后一行的「测试员 · tmp01 · 采购部 · 采购 · 本部门」是页面上新建出来的 |
| `e-org-depts.png` | 部门列表：总经办 / 采购部 / 销售部 / 仓储部（编码、排序、状态都在一屏里） |
| `e-org-roles.png` | 角色列表：数据范围 + **菜单码已经是中文**（"30 项 …"、"8 项 …"），不是 `purchase:request` 这种原样码 |
| `e-org-roles-edit.png` | 编辑「采购」角色：30 个勾选框三列铺开、9 项已勾，编码只读、数据范围可选 |

真机点过的写操作（`sys_oper_log` 对得上）：

```text
POST /api/v1/org/users            -> 200   新建「测试员 · tmp01」
POST /api/v1/org/users/5/reset-password -> 200   重置口令后 token_version 1（会话被踢）
PUT  /api/v1/org/roles/2          -> 200   采购角色勾上 inv:warn
POST /api/v1/org/depts            -> 200   新建「质检部 · QC」
```

> 验证完已 `reset_demo` 复原，上面这些测试数据不在当前库里。

### 上线 · 服务器同步（2026-12-02）

`~/eaw` 不是 git 仓库，照老办法：`git archive HEAD` → scp → 在 `~/` 就地解开（`deploy/.env` 不在包里，
原样保留）；两个镜像本地 `docker compose build` → `docker save` → scp → `docker load` →
`docker compose up -d`。动之前先 `pg_dump` 备了一份（29 KB）。

| 项 | 结果 |
|---|---|
| 容器 | `eaw-db` / `eaw-api` / `eaw-web` 三 healthy（db 没重建） |
| 迁移 | 容器启动日志 `Running upgrade 0012 -> 0013`；`alembic current` = **0013 (head)** |
| 结构 | `ck_kb_document_vector_status_valid => CHECK (vector_status = ANY (ARRAY[0,1,2,3]))`；`sys_config.is_secret boolean default false` |
| 数据 | 6 篇 / 42 块 / 4 账号都在（**没跑 `reset_demo`**，那会清库） |
| smoke | `bash deploy/smoke.sh` 五项全过：首页 200 / nginx healthz 200 / api healthz 200 / 登录 200 / 未登录 401 |
| 内存 | api **79.85 MiB**（期四实测 ≈97 MiB，新镜像反而轻一点）、web 4.25、db 37.82 |
| 新接口 | `GET /org/menus` 回 30 条（首条 `workbench:todo` 待办中心）；`GET /settings/runtime` 回 `embed`/`rerank` 两档 + `vector` 统计 |
| 前端包 | `dist/assets` 92 个文件里搜得到 `org/menus`（角色页）、`检索档位`（设置页）、`全部重灌向量`（文档页） |

上线前服务器那 6 篇是 `vector_status=2`（页面显示「向量化失败」，因为它们入库时还没有第 4 档），
看着像出了故障。在容器里跑了一遍 `python scripts/kb_reseed.py`（`off` 档不调模型，几秒完）：
6 篇全变 **`3 未启用`**，错误文本改成「未启用向量化：向量档是 off（EAW_EMBED_PROVIDER=off）」，
统计从 `failed=6` 变成 `unavailable=6`。**这是数据状态对齐，不是改了判定规则**——`3` 本来就是
"入库时就没启用"，只是这 6 篇入库时还没有这一档。

顺手修掉一个**只有服务器上才看得见**的显示问题：向量统计那行原来只列「已向量化 / 过期 / 失败 / 待处理」，
`off` 档下四个数全是 0，读起来像"6 篇什么状态都不是"。补上 `· 未启用 N`（`Configs.vue`，
`unavailable > 0` 才显示），见 `f-deployed-runtime-stats.png`：`共 6 篇 · 已向量化 0 · 过期 0 · 失败 0 ·
待处理 0 · 未启用 6`。dev 库里 `done=6`，所以这个空档在本地一直没露头（同 `AGENTS.md` §6 #5）。

**填 key 的位置补全了空槽**：服务器 `deploy/.env` 原来只有两个 provider 开关，没有
`BASE_URL` / `API_KEY` 的行，用户"找不到在哪里填"——现在模板与本机/服务器的 `.env` 里都有
成块的 9 行（三组各自的 base_url / api_key / model），行首注释写明"删掉 `# ` 再填值"。
服务器上改完 `docker compose up -d --force-recreate api` 生效；**更省事的做法是在页面
「设置 → 模型接入」填**：页面值覆盖 `.env`（D-027），不用 ssh、不用重启，而且 `reset_demo` 不会冲掉（D-033.4）。

**模型名换成在售的，并让一串 key 管两种能力**（`plan-changes.md` D-036）：

- 对话 `deepseek-flash`（实测 `GET /models` 只回 `deepseek-flash` / `deepseek-v4-pro`）；
  向量 `qwen3.7-text-embedding-flash`（默认 1024 维，与 `vector(1024)` 一致，**不用迁移**）；
  精排 `qwen3.7-text-rerank`（`gte-rerank-v2` 已于 2026-05-30 下线，不能再用）。
- **精排 key 留空 = 沿用向量那组的**：只继承 key，端点是两条不同路径、模型名也不同，
  所以不整组借。连通性测试同一口径，免得"向量能用、精排说我还没填 key"。
- 顺手修了两个会 400 的形状：精排不再发 `return_documents`（`qwen3.7-text-rerank` 不支持）；
  `EAW_EMBED_BATCH_SIZE` 默认 16 → **10**（百炼同步 `/embeddings` 一次最多 10 条）。

### 上线后补验 · `remote` 档真跑（2026-12-02 03:0x，dev）

用户把 DeepSeek 与百炼两串 key 填进 `backend/.env`（向量那串同时给精排用），重启后端后实测：

| 截图 / 命令 | 说明 |
|---|---|
| `g-remote-runtime.png` | 档位卡：向量与精排都「云端接口」、来源「环境变量」；向量模型 `qwen3.7-text-embedding-flash（1024 维）`、精排 `qwen3.7-text-rerank`；统计 **共 6 篇 · 已向量化 6**、指纹 `remote:qwen3.7-text-embedding-flash`（= 6 篇是**用百炼重灌出来的**，不是本地那批） |
| `g-embed-off-page.png` | 把向量档切到 `off`：生效「关闭」、来源「页面设置」，统计旁注明「当前档位为 off，历史向量不参与检索」——**6 篇状态仍是已向量化**，切档不回改历史（D-028） |
| `g-off-to-remote.png` | 再切回 `remote`：生效「云端接口」、来源「页面设置」，6 篇立刻恢复「已向量化」（指纹没变，不用重灌）——这就是门槛里的 `off → remote` |
| `g-remote-to-local.png` | 切到 `local`：生效「本地模型」、来源「页面设置」，统计变成 **已向量化 0 · 过期 6**，黄条写明「有 6 篇文档的向量与当前档位不一致，已暂停参与检索，需要重灌」——`remote → local` 的**旧向量暂停参与**在这一屏里同时可见 |
| `g-remote-answer.png` | 切回 `remote` 后真问一句「采购申请超过多少钱需要二级审批？」：命中 1 条、**0.665**（阈值 0.5），引用《采购管理办法》第三章，回答「单级审批、不设金额分级」——向量召回与精排打分都是百炼在算 |

补充两条命令行证据：

```text
POST https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings -> 200
  vectors=2 dims=[1024, 1024] model=qwen3.7-text-embedding-flash
POST https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank -> 200
  scores = [(0, 0.8574), (1, 0.0021)]
```

> ⚠️ 一条**已知缺陷**：`EAW_EMBED_MODEL` 一个字段同时服务 local 与 remote 两种 provider。
> 切到 `local` 时页面会显示指纹 `local:qwen3.7-text-embedding-flash`——实际加载的是
> `EAW_EMBED_LOCAL_PATH` 里的 bge-m3 权重，只是名字沿用了 `.env` 的 remote 模型名。
> 指纹只要稳定就能正确过滤，所以不影响检索；但**显示会误导**。真要修就得把
> "local 模型名 / remote 模型名"拆成两个字段（属于新配置项，这次没做，记进 `candidates.md`）。
>
> **当晚就修了**（`plan-changes.md` D-037）：新增 `EAW_EMBED_REMOTE_MODEL` / `EAW_RERANK_REMOTE_MODEL`，
> 页面「模型接入」填的模型名写进 `_REMOTE_MODEL`，表头改成「模型名（云端）」。
> 现在切到 `local` 显示的是 `bge-m3（1024 维）`、指纹 `local:bge-m3`，见 `h-local-model-name-fixed.png`。

### 门槛收尾 · 服务器回退与换账号看菜单（2026-12-02 04:0x）

| 截图 | 说明 |
|---|---|
| `h-server-local-fallback.png` | **`local 不可用 → 退 remote`**（服务器，容器里没装 torch）：把向量档选成 `本地 local` 后，生效仍是「云端接口」、来源「自动降级」，原因原文「这台机器没装本地向量依赖（sentence-transformers / torch），已按「自动回退」退到 remote」；同一屏里精排也是「云端接口 · 来源环境变量」——说明**精排 key 留空沿用了向量那串**（D-036）已经上线生效 |
| `h-local-model-name-fixed.png` | dev 切到 `local`：向量模型显示 **`bge-m3（1024 维）`**、指纹 `local:bge-m3`（修之前这里显示的是 `qwen3.7-text-embedding-flash`） |
| `h-buyer01-menu.png` | 超管在角色页给「采购」勾上「库存预警」保存后，`buyer01` 重新登录：侧栏「库存」下出现**库存预警**，顶部写「数据范围：只看本部门 · 菜单 9 项」，且没有「设置 / 客户管理 / 销售 / 生产 / 合伙人 / 智能体」——菜单跟着角色走 |

服务器这一轮同时把镜像重建成 D-036/D-037 的代码（`docker load` → `up -d`），
`deploy/.env` 里也把本地/云端模型名分成了两行；重灌 6 篇后 `alembic current` 仍是 0013、三容器 healthy。

### 二次收尾 · 模型接入回显与停用账号（2026-12-02 05:2x，dev）

用户问"模型配置那部分是不是假的、只是个前端按钮"，查出来正好相反（**写是真的，读是错的**），
于是补了 D-039；顺带把门槛里唯一没真点的「停用/启用」点了。

| 截图 / 命令 | 说明 |
|---|---|
| `i-ai-connect-env.png` | 「模型接入」三行全部「已就绪 · .env」：端点占位符 `跟随 .env：https://api.deepseek.com` / `…/compatible-mode/v1` / 完整 rerank 端点；密钥两行「已配置（.env），留空不改」、精排「留空 = 沿用 .env 向量那组的 key」；模型名 `deepseek-flash` / `qwen3.7-text-embedding-flash` / `qwen3.7-text-rerank`。**修之前这三行是空框 + 三个「未就绪」**，而同屏档位卡写着「云端生效」 |
| 三个「测试」全通 | 行下原文：`对话模型连通性：连通正常（852 ms）` / `向量模型连通性：连通正常（268 ms）` / `精排模型连通性：连通正常（279 ms）`。`.env` 模式下点得动了（修之前是 400「还没填端点」） |
| `j-user-disable.png` | 员工管理里停用 `buyer01`：状态 tag 变灰「停用」、操作按钮变成「启用」，其余三个账号照常「启用」（停用只作用于那一个账号） |
| 登录被拒 | 后端 `POST /auth/login` → **403** `{"code":"FORBIDDEN","message":"账号已被禁用，请联系管理员"}`；登录页 toast 抓到同一句原文，页面停在登录页；同一时刻 `sales01` 仍是 200 |
| 启用回来 | 再点「启用」→ 列表恢复「启用」→ `buyer01` 登录 **200**（演示状态已复原） |

## 封口（2026-12-02）

本文件到此结束，不再追加。五块 + 上线 + 门槛 + 四条后续决策（D-036 模型与 key 继承 / D-037 模型名拆分 /
D-038 组织管理顶级分组 / D-039 模型接入回显）全部落地，dev 与服务器行为一致。

封口时列的两条观察项在当天 05:2x 都已关掉（见「二次收尾」）：

- ~~「模型接入」三行在 `.env` 已配好时仍显示"未就绪"~~ → D-039 修好，页面现在写「已就绪 · .env」；
- ~~组织管理的「停用 / 启用」按钮没真点过~~ → 真点了一遍，登录被拒的文案也确认了。

留给下一期的东西：

- 期五展示包本身（`demo_up.ps1` / 90 秒脚本 / **截图组 + Pages 展示页**，不录屏，用 dev 环境）。

