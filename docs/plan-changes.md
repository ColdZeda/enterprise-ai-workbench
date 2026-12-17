# plan-changes

> 对 `docs/plan.md` 的修订记录。**只追加，不改写历史。**
> 每条必须能让读者**只看这一条就还原被替换的段落**：写清改的段落、"之前"原文、"现在"是什么。
> 单条超过 40 行，说明这是结构性改动，改用 `..\archive\plan-YYYYMMDD-HHmm.md` 存快照。

---

## D-001 定案迁移（2026-11-27）

`docs/plan.md` 由 `..\archive\final-plan-20261127.md` 迁入。迁移时的三处文本调整，均在头部：

| 位置 | 之前 | 现在 |
|---|---|---|
| 标题 | `# 企业 AI 工作台 · Final Pre-Plan` | `# 企业 AI 工作台 · 施工计划` |
| 文档性质说明 | `本文档为开工前最终基线（final pre-plan）` | 增加「本文是唯一施工基线；改动原地替换，理由写 `plan-changes.md`」 |
| 参照路径 | `archive/planning-v1/04-reference-audit.md` | 保持（文件实际位置未变） |

冻结件 `..\archive\final-plan-20261127.md` 已设只读，永不修改。

---

## D-002 定案前否掉的方案（2026-11-27 补记）

`docs/plan.md` 只写最终做法，不写被否掉的方向。讨论稿清理前，这里是唯一留存。

### 技术类

- **否掉 SQLite dev / MySQL prod 双驱动**：需要两套类型适配（参照项目为此写了专门的 `db-types.ts`），且"本地能跑上线报错"极难查。统一 PostgreSQL。
- **否掉内存向量 + Milvus**：Milvus 需 etcd + MinIO 三个容器共 1.4–1.85 GB，2C2G 跑不动。改 pgvector，向量与业务同库，权限过滤可进 SQL。
- **否掉 `(enterprise_id, id)` 组合外键**：单租户下 `enterprise_id` 恒为 1，这笔复杂度防的是不会发生的问题。改为单列外键 + 服务层校验归属。**不宣称具备完整多租户隔离。**
- **否掉 `canonical_payload_hash`（P0）**：真正的防线是"不接受客户端回传 payload + DTO 校验 + 权限 + 版本 + 事务"。若要加，需先定 canonical JSON 规范，否则会成为"偶发 409 查不出原因"的来源。
- **否掉 python-jose**：有公开的算法混淆漏洞。改 PyJWT，固定 alg/iss/aud。
- **否掉 Bearer + localStorage**：改 httpOnly cookie + CSRF。
- **否掉全局 base repository 自动租户过滤**：难以可靠覆盖原生 SQL、复杂 join、批量写入、后台任务和显式绕过。改为明确的领域查询 + 服务层校验 + 负向测试。

### 业务类

- **否掉真 DAG 工作流引擎**：参照项目的节点表本身不执行（有表、有 UI、运行时从不读取），照抄等于复制它的伪工作流。差异化改押在「受控工具 + 人审 + 审计 + 补偿」。
- **否掉 PO—收货—发票三单匹配**：语义上 PR ≠ PO，应付 ≠ 发票。P0 只做「申请—收货—应付核对」。真三单匹配需要 PO、发票及明细、数量/金额容差与异常处理，属独立立项。
- **否掉 `submit_draft` 工具**：与状态机矛盾（`ai_draft` 创建即 `pending`，工具又"转 pending"）。确认只生成 PR 草稿，提交审批走独立人工 API。
- **否掉"入库纠错只做 `adjust` + 备注"**：只调库存会留下错误应付。改为未付款整单撤销（反向流水 + 收货 reversed + 应付 void）。
- **否掉 `fin_payment.refund` 状态**：退款与付款是不同业务事件，不当作付款生命周期的下一态。
- **否掉"每触点最多 3 个工具"这类数字上限**：会逼出上帝工具。改为实质性约束（职责不重叠、schema/权限/审计明确、单次运行轮数/超时/token 预算）。
- **否掉部分收货进 P0**：P0 整单一次收货，`receipt_status` 字段预留。
- **否掉多租户切换、移动端 H5、商城、官网 CMS、可视化审批流设计器、DAG 编辑器**。

### 参照来源类

- **否掉把 `qzt`（行简）当参照**：业务层很厚（195k 行 / 252 表）但认知成本过高，且它的 AI 是"三个孤岛"（RAG、场景提示词、MCP 工具互不相通）。只借用过它的「工具 → 权限映射 + 默认拒绝」思路，未留在最终方案里。
- **否掉"直接 fork 参照项目改造"**：法律上可行（Apache-2.0），但面试权重与原创性都会打折。改为净室复刻：看形态、不看代码。

---

## D-003 工程基线落地时的实现级决定（2026-11-29）

开工后追加。均为**实现级**（不触碰 `plan.md` 的范围与技术选型），记录原因以免下次踩同一个坑。

### D-003.1 配置文件一律 ASCII，中文注释只放 `.py`

**现象**：`alembic upgrade head` 直接崩在 `UnicodeDecodeError: 'gbk' codec can't decode byte 0x8e`。
**原因**：`alembic.ini` 由 Alembic 用 `encoding="locale"` 读取，Windows 中文环境即 GBK；文件里任何非 ASCII 字节都会炸。同理 `.env` 被 PowerShell 的 `Set-Content` 回写会变 GBK 乱码。
**做法**：`alembic.ini`、`.env`、`.env.example` 全部只写 ASCII，中文说明移进 `alembic/env.py` 与文档。**新加任何被外部工具读取的配置文件都照此办理。**

### D-003.2 依赖写区间，精确版本由 `uv.lock` 锁定

`pyproject.toml` 用 `>=x,<y` 区间，CI 用 `uv sync --locked`。理由：写死 `==` 会与 `uv.lock` 重复维护，且补丁版本升级要手改两处。

### D-003.3 显式依赖 `tzdata`

**现象**：`ZoneInfo("Asia/Shanghai")` 抛 `ZoneInfoNotFoundError`，但错误信息被我自己的校验包装成"时区名不合法"，误导排查方向。
**原因**：Windows 和 `python:3.12-slim` 都不带 IANA 时区库。
**做法**：加入运行时依赖 `tzdata`。

### D-003.4 pytest 用会话级事件循环

**现象**：session 级异步夹具报 `ScopeMismatch`。
**做法**：`asyncio_default_fixture_loop_scope = "session"` 且 `asyncio_default_test_loop_scope = "session"`，全流程共用一个 loop，退出时统一 `dispose_engine()`。

### D-003.5 ruff 关闭 `RUF001/002/003`

这三条规则查"看起来像 ASCII 的全角标点"。本项目注释、提示文案、错误信息**通篇中文**，全角标点是正确写法，不是陷阱。其余规则（含 `S` bandit 系列）保持开启。

### D-003.6 业务接口套信封，探针不套

`/api/v1/**` 统一 `{code, message, data, trace_id}`；`/healthz`、`/readyz` 返回裸 JSON，便于监控直接读。HTTP 状态码保持语义正确（404 就是 404），不搞"一律 200 + code 判错"。

### D-003.7 本地端口与命名

compose project `eaw`；容器 `eaw-db`；卷 `eaw-pgdata`；DB 端口 5432（与机器上 3306 的 MySQL 不冲突）；API 端口 8000。与 commerce-core 共用服务器时靠 8080 端口切换，不共用容器。

### D-003.8 首个迁移只做 pgvector

扩展单独一个 revision，不与建表混在一起——否则回滚时分不清"删扩展"和"删表"的先后。

### D-003.9 后端不打包安装

`backend/` 是 uv 的"虚拟项目"（无 `[build-system]`），`app/` 靠工作目录导入；pytest 需 `pythonpath = ["."]`。

### D-003.10 本地口令

`deploy/.env` 与 `backend/.env` 用同一个仅本地口令 `local-dev-only-change-me`。两处需手动保持一致；`.env` 永不进 Git，`.env.example` 只放占位值。

---

## D-004 认证与权限落地时的实现级决定（2026-11-29）

### D-004.1 会话撤销用 `sys_user.token_version`，不新增会话表

plan §6.3 要求"退出 / 改密 / 禁用 → 服务端 jti 拉黑 + refresh session 失效"。
实现方式是给 `sys_user` 加 `token_version`，JWT 带 `ver`，与库里不一致即 401。

**代价（写清楚，不当没发生）**：撤销粒度是**该用户全部设备**，做不到"只踢某一个设备"。
真要做单设备撤销/会话列表，需要新增一张 `sys_auth_session` 表——那是**范围级改动**（新表），
未开工，等用户决定。这一条不影响期一任何门槛。

### D-004.2 登录失败限流放进程内存

5 次失败锁 5 分钟，键是 `(用户名, IP)`。边界：进程重启清零、多副本不共享。
P0 是单实例部署（plan §9.1 三容器、2C2G），换 Redis 是净负担。多副本时再换。

### D-004.3 权限判断只认 `Principal`，不就地查 `User`

数据范围来自**角色并集**，就地查询容易在某个分支忘了查就当成超管。
改为鉴权依赖里一次性算好 `Principal`（菜单码集合 + 数据范围），之后全是纯内存判断。

角色数据范围取**最宽**的那个角色（采购员同时是部门主管 → 按主管看）。
这条口径必须唯一，否则列表与详情会算出不同答案。

### D-004.4 角色的写操作要求超管

角色决定菜单码与数据范围，允许非超管改角色 = 允许他给自己提权。
另外非超管**分配**角色时，角色里每个菜单码都必须是他自己有的（`_assert_actor_can_grant`）。

### D-004.5 CSRF 放中间件，默认拒绝

不放路由依赖：依赖会被忘。中间件对所有 `/api/v1` 的非安全方法生效，
唯一白名单是 `/api/v1/auth/login`（此时还没有 CSRF cookie，只做 Origin + Fetch Metadata 校验）。
三道一起用：双重提交、Origin、`Sec-Fetch-Site`。

### D-004.6 Cookie 命名与作用域

| Cookie | httpOnly | path | 说明 |
|---|---|---|---|
| `eaw_access` | 是 | `/` | 登录态 |
| `eaw_refresh` | 是 | `/api/v1/auth` | 其它接口连收都收不到 |
| `eaw_csrf` | **否** | `/` | 前端要读它放进请求头 |

prod 三个名字统一加 `__Host-` 前缀（强制 Secure + Path=/ + 无 Domain）；
dev 走 http://127.0.0.1 不能用 Secure，因此不加前缀。

### D-004.7 去掉 Alembic 的 `post_write_hooks`

`console_scripts` / `exec` 两种 hook 都依赖从 PATH 找 ruff，Windows、CI、Docker 三处路径不一致，
autogenerate 时会报 `Could not find entrypoint console_scripts.ruff`。CI 本来就跑
`ruff format --check`，hook 属于重复且不可移植的机制，直接删。

### D-004.8 测试隔离用 TRUNCATE + 重新种子

每个用例前 `TRUNCATE sys_user, sys_role, sys_dept, enterprise RESTART IDENTITY CASCADE`
再跑一遍 `seed_demo_data`。数据量极小（4/4/4），比事务回滚直观：出问题时连库看到的就是该用例状态。

### D-004.9 bcrypt 直接用，不经 passlib

bcrypt 5.0 对 >72 字节口令**抛错**而不是静默截断，正合需要：在 `hash_password` 里显式拒绝，
避免"两个不同口令都能登录"。不走 passlib 是少一层适配与版本兼容坑。

### D-004.10 用户列表分页在 SQL 层

`LIMIT/OFFSET`，`total` 用同一套过滤条件（含数据范围）先算。不做"取全量再切片"。

### D-004.11 血泪教训：不要用 shell 改源码

用 `Get-Content -Raw | Set-Content -Encoding utf8` 改两个 `.py` 文件，PowerShell 5.1 按 GBK 读取，
中文注释全部变成乱码，还丢了字节。**结论：源码只用结构化编辑工具改，shell 只做只读检查与文件移动。**
（与 D-003.1 同源问题：Windows 默认 ANSI 编码。）

---

## D-005 采购链落地时的实现级决定（2026-11-29）

### D-005.1 基线修正：`pr_receipt` 的唯一性改成部分索引

| 位置 | 之前（v1.0 §3.3） | 现在（v1.1） |
|---|---|---|
| `pr_receipt` 约束 | `UNIQUE(enterprise_id, request_id)` | `UNIQUE(enterprise_id, request_id) WHERE status='posted'` |

**为什么改**：原写法与 §4.1「撤销收货后 PR 回到 `approved`」自相矛盾——撤销掉的那张收货单
仍占着唯一键，重新收货必然撞键。改部分索引后，"同一时刻只有一张有效收货单"这个意图不变，
防重复入账的能力也不变（并发收货仍由它拦住），但撤销后可以再收。
`plan.md` §3.3 已原地替换为现在的写法。

### D-005.2 单号：PG 序列 + `nextval()`，计数器不按天重置

三个序列 `seq_pr_request_no` / `seq_pr_receipt_no` / `seq_fin_payment_no`，由迁移建立。
`nextval` 原子、不占事务锁；事务回滚会**跳号**，这是刻意的取舍：宁可跳号，不可重号。

已知外观缺陷：计数器按单据类型全局递增，所以会出现 `PR-20261129-0001` 之后是
`PR-20261130-0002`，不是每天从 0001 开始。要做到按天重置需要号段表——那是新增表，
属范围级改动，未做。

### D-005.3 `fin_payment` 提前到本期建表（空表）

撤销收货的第三个条件是"不存在已生效的 `fin_payment`"（决定 23）。没有这张表，
这个条件只能写成一个永远为真的假判断——那等于没实现。所以期一把表建好、逻辑不写，
撤销判定按真实 SQL 查。付款页与付款幂等仍在期三。

### D-005.4 收货事务的实现细节

- **锁顺序**：先锁 `pr_request` 行，再按 `md_item.id` **升序**锁物料。
  两笔并发收货如果各自按不同顺序锁 A、B 会互相等待成死锁，固定顺序是标准解法。
- **防重复入账三层**：`pr_request` 行锁（第二个请求等第一个提交后看到 `receipt_status=full`
  → 409）、部分唯一索引 `uq_pr_receipt_posted_request`、流水上的
  `uq_inv_movement_ref_item_type`。任何一层单独失效都还有另外两层。
- **应付到期日** = 业务日（`Asia/Shanghai`）+ 供应商 `credit_days`。
- **金额**：`qty × unit_price` 逐行 `ROUND_HALF_UP` 到分，再求和；总额只由服务端算。

### D-005.5 撤销收货的数据范围按"来源申请所属部门"判定

收货单本身没有 `dept_id`（它的归属来自申请）。所以撤销时先锁收货单，再用
`get_request()` 校验可见性——越权一律 404，与"不存在"同码。
最初写成按 `received_by` 判定，测试立刻暴露：部门口径的采购员撤销自己部门的单会被误拒。

### D-005.6 `TRUNCATE ... CASCADE` 清不干净业务表

`enterprise_id` 按 plan §3.5 只是普通列、不建外键，因此 `TRUNCATE enterprise CASCADE`
到不了 `md_item` / `pr_request` 等表。测试夹具改为**显式列出全部 16 张表**，
并单独 `ALTER SEQUENCE ... RESTART` 重置单号序列。

### D-005.7 种子历史单据走真实业务服务

`app/seed` 造那 2 张历史单时，调用的是 `create_request → submit → approve → post_receipt`
而不是手写 INSERT。手写 INSERT 的种子数据迟早和业务逻辑跑偏（金额算错、流水漏写、应付漏建）；
走服务层意味着**种子跑通就等于收货事务跑通**。代价是种子慢一点（毫秒级，可接受）。

逾期应付是造完之后把 `due_date` 往前挪 5 天并加备注——这一点是刻意的数据加工，写在这里备案。

---

## D-006 AI 层落地时的实现级决定（2026-11-29）

### D-006.1 "LLM 不进事务"用**签名**保证，不靠自觉

`gateway.chat()` **不接收 `AsyncSession`**——函数签名里就没有数据库，所以物理上不可能在事务里调。
配合调用方显式收尾：

    gather(读) → rollback(结束只读事务) → gateway.chat(纯网络) → commit(新事务写台账)

为什么需要显式 rollback：SQLAlchemy 在第一条 SELECT 时就 `BEGIN`，鉴权依赖已经查过用户与角色，
如果不收尾，20 秒的模型调用期间连接一直挂在 `idle in transaction` 上，连接池会被慢慢吃干。

**可执行证据**：`test_llm_call_holds_no_db_transaction` 在模型调用那一刻查
`pg_stat_activity WHERE application_name='eaw-api' AND state='idle in transaction'`，断言为 0。

### D-006.2 规则引擎宁可说"不懂"，不许猜

初版把「采购价多少」这类**没带物料编码**的问题路由到 `query_price_history`，工具拿不到物料
只能随便取一个——那是在编数据。改为：抠不到物料编码就返回帮助文本（`help_text()`）。

同理，工具失败也要写台账（`execution_status=failed` + 错误串），否则"AI 说查不到"
和"工具报错"在事后完全分不开。

### D-006.3 `write` 档在**注册时**就进不来，不是运行时才拦

`registry.register()` 第一行 `assert_policy_allowed(spec.policy)`，`write` 直接抛
`WritePolicyForbidden`。`invoke()` 再判一次，防"绕过 register 直接塞进 dict"。
测试同时覆盖这两条路径，且断言 `all_tools()` 里不存在 write 档。

### D-006.4 工具可用性 = 场景白名单 ∩ 用户菜单码

模型只能看到交集里的工具。它若幻觉出一个没给它的工具，**不执行**，而是把
`{"error": "该工具不在本次允许范围内"}` 作为 tool 消息回给它——既不执行，也不假装执行过。

### D-006.5 `scene` 用枚举，未知值 422

前端只能传枚举值，服务端不接受任意场景字符串。否则等于把"提示词注入面"开给客户端。

### D-006.6 降级必须在回复里显式标注

`rules.compose_degraded_note()` 会把 `no_endpoint` / `timeout` / `http_5xx` 翻译成一句人话
附在回复末尾。**不能假装是模型答的**——这是演示可信度的一部分。

### D-006.7 台账集中写入，非超管只看自己的

`ai/ledger.record_action()` 是 `ai_action` 的唯一写入点（plan §5.6）。
`/assistant/actions` 对非超管只返回 `user_id == 自己` 的记录：别人的动作链里带供应商报价。

### D-006.8 `httpx` 提到运行期依赖

网关要发 HTTP 请求，它不只是测试依赖。原先只在 `dev` 组里。

### D-006.9 冒烟脚本改用 Python，不再用 PowerShell 发中文 body

PowerShell 5.1 的 `Invoke-WebRequest -Body <string>` 会按 ANSI 编码发出去，
服务端收到乱码 JSON → 意图识别全部落空 → 冒烟看起来"全走兜底"，实际是测量工具坏了。
一次性脚本放 `backend/.scratch/`（已被 `.gitignore` 覆盖），跑法与 pytest 同栈（httpx）。

### D-006.10 台账写入前统一洗成 JSON 安全形状

`AiAction.args` / `result` 是 JSONB，但工具有的返回 `Decimal`（金额）、有的返回 `datetime`。
直接把 `Decimal` 塞进 JSONB 会在 `json.dumps` 那一步炸，**报错位置离现场很远**
（`json/encoder.py:180`），排查成本高。

处理：`ai/ledger.jsonable()` 递归把 `Decimal`/`datetime`/`date` 转字符串、未知类型转 `str`，
在 `record_action` 里统一调用。不让每个工具都记得自己转型。

### D-006.11 JSONB 字段的类型标注用 `dict[str, Any]`，不用 `dict[str, object]`

`Mapped[dict[str, object]]` 会让 mypy 把 `payload.get("items")` 推成 `object`，
后续 `.items()` / 迭代全部报 `attr-defined`。改用 `dict[str, Any]`。
**只改类型标注，不动 DDL**，没有迁移。

---

## D-007 草稿与确认协议落地时的实现级决定（2026-11-29）

### D-007.1 幂等不靠新增列，靠部分唯一索引 + 状态

`ai_draft` 没有 `idempotency_key` 列，也没有加。理由：

- 同一草稿只能生成一张单，物理上已由 `pr_request.source_draft_id` 的**部分唯一索引**保证；
- 重复确认时草稿已是 `confirmed`，直接返回那张已有单据（**幂等成功，不是 409**）。

`idempotency_key` 仍然收、仍然校验非空（客户端漏传要报错），只是不作为去重主键。
真要按 key 去重得加列 + 迁移，收益不抵成本，记在这里备用。

### D-007.2 确认时金额一律重算，草稿里存的 amount 只作展示

`confirm_draft` 只采信 `qty` 与 `unit_price`，逐行 `qty × unit_price` 四舍五入到分再求和。
**草稿 payload 里存的 `amount` / `total_amount` 不参与落库**。有测试专门篡改草稿金额后确认，
落库金额仍是正确值。

### D-007.3 `stale` 的判定字段写死在这几项

`stock_num`、`purchase_price`、物料 `status`、供应商 `status`（另含"记录被删除"）。
判定在确认事务内做，变了就：草稿标 `stale` → 409，并把人话原因带回去。

为什么不比对更多字段：比对越多越容易误报，而这四项正是"这份建议为什么成立"的全部依据。

### D-007.4 草稿归属 = 生成它的动作的 `user_id`

草稿本身没有 `owner` 列。越权判断走 `draft → action.user_id`：

- 列表：非超管 join `ai_action` 只出自己的；
- 详情/确认/驳回：`assert_owner()`，不是本人且非超管 → 403。

数据范围另外判一次（`ensure_visible`，按 payload 里的 `dept_id` + 动作的 user_id）。

### D-007.5 确定性入口走的是**同一个** draft 工具

`POST /assistant/drafts/suggest` 不是"另一条写入路径"，它调用 `registry.invoke("draft_purchase_request")`，
和模型调用的是同一段代码、同一套策略校验、同一份台账。差别只是"谁来触发"。

### D-007.6 越权建单必须留痕，所以准入检查放在工具里

路由依赖只能拦住"请求"，拦不住"这次尝试没进台账"。`suggest` 因此只要求 `workbench:todo`，
真正的 `purchase:request` 校验在 `registry.invoke()` 里做；`suggest` 捕获异常后
**先写一条 `execution_status=failed` 的 `ai_action` 再抛出**。

这直接对应 plan §7 期二门槛的「低权限用户请求建单被拒，且记入 `ai_action`」。

### D-007.7 修订也单独记一条动作

`revise_draft` 不改原来那条 `ai_action`，而是新增一条（`tool_name=revise_draft`），
`result.changes` 存本次字段级 diff。这样"这份草稿被改过几次、每次改了什么"在台账里可追溯。

### D-007.8 查草稿的变更历史用 JSONB 取值过滤

`changes_of_draft()` 用 `AiAction.result["draft_id"].as_integer() == draft_id` 在库里过滤，
而不是把台账整本捞出来在内存里筛——台账会一直增长。

---

## D-008 前端落地时的实现级决定（2026-11-29）

### D-008.1 模板锁 v2.10.0 的 commit，不跟 main

`vue-element-plus-admin` 的 main 已经跳到 3.1.0 新栈（Vue 3.6 / Vite 7 / Element Plus 3 路线），
与本项目锁定的 Vue 3.5 / Vite 6 / Element Plus 2.9.2 不一致。因此按
`git ls-remote --tags` 找到的 **v2.10.0 = `a65b3f5a4556044a84a3fcdd8036d995b627d065`** 取快照，
一次性拷入 `frontend/`（不带 `.git`），此后**它就是本项目源码**，与模板仓库再无关系。

删掉的：`mock/`（改成真后端）、`plop`/`scripts`/`.husky`/`.github`（与本项目无关的脚手架）、
模板演示页（`Components`/`Example`/`Function`/`Guide`/`Level`/`hooks`/`Dashboard`/`Authorization`）。
留的：`layout`（含四种布局与标签页）、`store`、`utils/routerHelper`、`components`（Form/Table/Icon…）、
i18n 与主题。理由：这些是"观感不同但工程套路一致"的复用面，重写一遍没有额外价值。

### D-008.2 请求层改造：不再有 Authorization 头

模板把 token 放 localStorage、每个请求加 `Authorization` 头。本项目登录态只在 httpOnly cookie 里，
所以 `src/axios/index.ts` 不再注入令牌，`axios.create({ withCredentials: true })` 带 cookie。

**CSRF 双重提交**在前端只需一步：写请求从 `eaw_csrf` cookie（唯一 JS 可读的 cookie）取值，
放进 `X-CSRF-Token` 头。cookie 名与头名在 `src/constants/index.ts` 里与后端
`core/config.py` / `core/csrf.py` 对齐，改一边必须改另一边。

顺带把 `SUCCESS_CODE` 从 `0` 改成 `'OK'`：后端信封的 `code` 是字符串（`core/responses.py`），
模板这一处写死的是数字，不改的话所有成功响应都会走"失败"分支。

### D-008.3 路由准入用菜单码，不用角色名

后端只下发扁平的 `menu_codes`（`core/menus.py` 的 10 个码），不返回路由树。新增
`src/utils/menuRoute.ts`：路由上带 `meta.menu` 就必须持有该码，父级只要有存活子级就留下。
前端**不出现任何角色名判断**——角色 → 权限的映射只发生在后端。

### D-008.4 `dev_origins` 增加 4000 端口

Vite dev server 在 4000，代理到 8000。`changeOrigin: true` 只改 `Host`，**不改 `Origin`**，
所以后端收到的 `Origin` 仍是 `http://localhost:4000`，而 `CSRFMiddleware` 的 Origin 白名单里只有
5173 → 所有写请求 403。处理：`dev_origins` 默认值补上 4000（localhost 与 127.0.0.1 各一条）。
仅 dev 生效，prod 同源用不到。

### D-008.5 口令永不进 localStorage

模板的"记住我"会把用户名+口令一起持久化。改为只记账号：登录页只把 `username` 写进 store，
`password` 用完即弃。口令本来就只该在内存里活一次提交的时间。

### D-008.6 幂等键由前端生成，不持久化

`confirm` 的 `idempotency_key` 用 `crypto.randomUUID()` 现场生成。它不需要跨刷新一致：
真正的幂等底座是"草稿状态 + `pr_request.source_draft_id` 部分唯一索引"（D-007.1）。
持久化它反而会制造"重放旧键"的错觉。

### D-008.7 前端 env 文件进 Git

根 `.gitignore` 的 `.env.*` 规则是为后端 `.env` 设计的，会连 Vite 的 `.env.base` / `.env.pro` 一起忽略。
这两个文件里**只有公开的构建配置**（接口前缀、是否 mock、标题），必须进仓库，否则别人 clone 下来跑不起来。
处理：为 `frontend/.env.base`、`frontend/.env.pro` 加例外；`.env.local` 之类仍忽略。

### D-008.8 `data/` 规则会吞掉前端源码里的图标清单

根 `.gitignore` 的 `data/` 本意是后端运行期数据目录，但 git 的规则是**任何层级**名为 `data` 的
目录都忽略。`src/components/IconPicker/src/data/`（模板用 `icon` 脚本生成的图标名清单，76 KB）
因此没进仓库——本地文件在、CI 里没有，`vue-tsc` 报 `Cannot find module './data/icons.ep'`。

这个坑很隐蔽：本地全绿，只有 CI（干净克隆）才炸。处理：给这一个目录加白名单，
并把"新建目录别叫 data"写进 `AGENTS.md` §5。

---

## D-009 期三插入「人工业务链界面」段（2026-11-29）

### D-009.1 plan §7 的期三清单从 3A 开始，但第一条验收顺序还没兑现

**改的段落**：`plan.md` §7「期三 · 主要业务域」的清单（3A-1 KB / 3A-2 CRM / 3B 销售订单 / 3C 工单）。

- **之前**：期三直接从「3A-1 知识库」开始，采购/审批/收货/库存/应付只有后端接口、没有页面。
- **现在**：期三先做一段 **3-前置 · 人工业务链界面**，再进 3A：
  采购申请（列表+新建+详情+提交流程）→ 审批 → 收货 → 库存 → 应付付款。

**理由**：`plan.md` §1.4 写的验收顺序是「正确的人工业务链 → 受控的 AI 写路径 → 扩功能覆盖」。
期二把第二条做完了（AI 草稿能落库），可第一条**一个界面都没有**——库里已有 4 张采购单，
界面上只能看到 AI 草稿，看不到单子。这跟"先人工链"的顺序是反的。

另外 3B 里的「应付与付款页」和前置段里的应付页是同一张 `fin_payable` 的两侧，先做前置段能把 3B 拆小。

**授权**：2026-11-29 用户明确答复"按你建议来"，建议内容即"先做采购申请列表 + 审批页"。

**范围**：只调已有接口，不新增表、不新增菜单码（用现成的 `purchase:request` / `purchase:approve` /
`inv:stock` / `fin:payable`），不新增后端接口。收货/库存/应付三个页面待做，仍在这一段里。

### D-009.2 列表不返回明细行，不要为了列表好看去补 N+1

`GET /purchase/requests` 用 `RequestOut` 序列化，但查询没有 eager-load `items`；异步会话下
惰性加载会直接报错，所以列表里 `items` 永远是空数组。前端列表页因此不显示「明细 N 行」，
改成显示「理由」，明细只在详情抽屉里看（详情走 `get_request`，那里有 items）。

没有在列表里加 `selectinload(items)`：一页 10 张单 × 每张几十行，只为显示一个行数就把整行明细拉出来，
是拿带宽换一个没人看的数字。真要显示行数应当加聚合列，那是后端改动，等有需求再提。

### D-009.3 审批意见输入框必须在按钮上方

第一版把「审批意见」输入框放在 `RequestDetail` 之后，位置在按钮下面。真实点一遍就发现动线不对：
人会先看到「审批通过」并点掉，再回头找哪里写意见。

改为：意见框移进详情组件内部，紧贴按钮上方，`canReview || canCancel` 时才出现，
用 `v-model:comment` 与父组件双向绑定。

---

## D-010 付款接口落地（2026-11-29）

`POST /fin/payables/{id}/payments` 与 `GET /fin/payables/{id}/payments` 是**新增接口**，
范围在 plan §7「3B · 应付与付款页（含付款幂等）」里已定，用户 2026-11-29 明确同意后实施。
以下只记实现级决定。

### D-010.1 幂等靠唯一约束兜底，"先查"只是快路径

库里本来就有 `UNIQUE (enterprise_id, idempotency_key)`（期一建表时定的）。所以顺序是：

1. 锁应付行（`SELECT ... FOR UPDATE`）；
2. 用 key 查一次付款：命中且**同一应付 + 同一金额** → 直接返回原单，标 `replayed=true`；
3. 没有命中才继续走状态校验与入账；
4. 真并发时两个请求都过了第 2 步，最终由唯一约束裁决 —— `commit()` 抛 `IntegrityError`
   就回滚、重查一次、按重放返回。

**不同金额复用同一个 key** 一律 409：那不是重试，是客户端 bug，静默接受会掩盖两份不同的账。

### D-010.2 客户端只能决定"这次付多少"，不能决定"现在共付多少"

`amount` 是本次付款金额；`paid_amount` 由服务端 `+= amount` 算，客户端传什么都不采纳。
超额（`amount > 未付余额`）直接 400 且**不落半笔**——先校验再写，不留"付了一部分又失败"的中间态。
库里还有 `CHECK (0 <= paid_amount <= amount)`，服务层写错也会在写入那一刻炸。

### D-010.3 锁应付行把"同一张应付的付款"串行化

同一张应付的两次付款同时到达时，第二个请求在行锁上等，拿到锁时读到的 `paid_amount` 已经是新的，
于是超额判断天然正确——不需要额外的乐观锁字段。不同应付之间不互相阻塞。

### D-010.4 付款**不反写**采购申请，撤销收货的三条件不变

`paid_amount / status` 只写在 `fin_payable` 上；`pr_request.approval_status` 一动不动
（plan §4.1 的三轴分离）。反过来，付款会**挡住撤销收货**：
撤销的三条件之一就是"不存在已生效的 `fin_payment`"，现在这条有测试了
（`test_paid_payable_blocks_receipt_reverse`）。

### D-010.5 不给 `fin_payment` 加 `refund` 状态

plan §12 决定 24：退款是独立的业务事件，不是付款生命周期的下一态。所以本次只写 `posted`，
`void` 保留给"付款录错需要作废"这种场景，退款另开表/另开流程。

### D-010.6 前端幂等键仍然现场生成

与 D-008.6 一致：`crypto.randomUUID()`，不持久化。真正防重复的是"这条草稿/这张应付当前状态"，
持久化旧 key 只会制造"重放上一次付款"的错觉。

### D-010.7 状态文案的键名照抄 DDL，别按英文习惯猜

我先写成 `partial`，实际库里是 `partially_paid`（`CHECK status IN ('unpaid','partially_paid','paid','void')`），
页面上就出现"部分付款"显示成原始状态码。这类枚举**以迁移/模型里的 CHECK 为准**，
不要凭语感写——和 D-009 里流水类型 `in/out` 是同一类错误，一天之内犯了两次。

---

## D-011 3A-1 知识库落地（2026-11-30）

plan §7 的 3A-1 只写到"文档上传/切片/权限/版本恢复/问答/拒答"一行，落地时的决定记在这里。
**新增两张表属范围级改动**，用户 2026-11-30 明确同意后实施。

### D-011.1 新增 `kb_document` / `kb_chunk`（范围级）

plan §3 的 17 张表清单里没有知识库表。迁移 `0004_kb_tables.py`：
文档表带 `category` / `perm_scope` / `perm_targets` / `vector_status` / `chunk_count` / `version` / `is_current`；
切片表带 `ordinal` / `section_path` / `text` / `embedding vector(1024)` / `embedding_model`。
**改前**：17 张表；**改后**：19 张。

### D-011.2 向量维度锁 1024，写进 DDL

`vector(1024)` 是表结构约束，不是配置项。换 512 / 768 维模型要新迁移 + 全量重灌。
1024 是 `bge-m3` / `bge-large-zh-v1.5` / `text-embedding-v3` 的共同维度，三档 provider 可以共用一份 DDL。

### D-011.3 provider 三档，prod 不跑精排

`EAW_EMBED_PROVIDER` / `EAW_RERANK_PROVIDER` 各三档：`local` / `remote` / `off`。
dev 用本地（`bge-m3` + `bge-reranker-v2-m3`，权重复用另一项目），prod 走百炼 API。
**2C2G 上不跑精排**：实测 758 MB / 10 对 2.9 s（数据在 `candidates.md`），所以 prod 的 rerank 只能 remote 或 off。

### D-011.4 拒答阈值 0.5 来自实测

297 块语料、20 题：可答题精排分 0.876–0.999，不可答题 ≤0.087，阈值定 **0.5**，两端各余 0.38 / 0.41。
配置项 `EAW_KB_ANSWER_MIN_SCORE`。**换 provider 或语料大改必须重标**，它不是常数。

### D-011.5 问答先做抽取式，不接生成

plan 只要求"能问答且能拒答、引用可展开"。当前答案是命中切片的原文 + 出处，不调模型改写——
引用不会说谎，也避开"模型改写后引用对不上"。接生成是后续（要走 `ai/gateway` 并做引用校验）。

### D-011.6 四处收窄

- **`role` 可见范围暂不生效**：`Principal` 里没有角色 id 集合，这类文档对所有人不可见（宁可不显示，不越权）。
- **`off` 档关键词检索是字符二元组**，不是 `jieba + to_tsvector`；语料上千后要换真索引。
- **PDF 只取文本层**，扫描件直接报错，不做 OCR（2C2G 跑不动 `pdfplumber` / `camelot`）。
- **种子文档 6 份**（plan §6 写的是 3 份）：评测集需要跨主题的干扰项，3 份分不出"召回没中"和"排序错"。

### D-011.7 版本恢复的语义（2026-11-30 落地）

plan 只写了"版本恢复"四个字，具体语义是这里定的：

- **按内容哈希判重**：同名重传时，`sha256` 相同就不生成新版本，直接返回现有版本
  （响应里 `created_new_version=false`）。否则每点一次上传就多一个版本，恢复功能就废了。
- **版本只增不删**：`version = 上一版 + 1`，旧版 `is_current=false` 但**行还在、切片还在**，
  回滚只翻 `is_current`，不重建切片、不重算向量。
- **检索只认 `is_current`**：不这么改的话，同一段话会以两个出处出现在答案里。
- **没有删除接口**：文档和版本都不提供删除（与 §1.9"AI 永不删除"同源，人工也没给入口）。
  传错的靠"重传覆盖 + 回滚"绕，真要清理只能手工进库。

---

## D-012 部署降级为可选，展示改以「本机可起」为准（2026-11-30）

**触发**：用户定调——部署上线不是必须的，本地能跑起来、能在本机做流程展示就算成立；
2C2G 上我们的本地方案肯定跑不动，真要验就用 `remote` 档验。

### D-012.1 期四交付改写

**改的段落**：`plan.md` §7 期四。
**之前**：`| 交付 | 三容器部署、**2C2G 实测**（冷启动/上传/检索/备份）、README |`
**现在**：`| 交付 | **本地三容器可起**（一条命令起前端 + 后端 + 库）；**2C2G 只验 `remote` 档**（冷启动/上传/检索）；README |`
线上部署从必做降为可选；**本地三容器保留为必做**——它是"能起来"的唯一证明，也是部署的一半。

### D-012.2 期五改名为唯一对外出口

**改的段落**：同一节期五标题与交付表。
**之前**：标题「展示包（不是第一次能投简历的节点）」；评测「题量扩展至 30/30/15，出报告」。
**现在**：标题「展示包（**部署可选后，这是唯一的对外出口**）」；演示新增「**本机一条命令起全栈**（`scripts/demo_up.ps1`）」；评测条目**改可选**。
验收标准从"有线上 URL"改成"**任何人拿到仓库，15 分钟内能点完全部动线**"。

### D-012.3 2C2G 只验 `remote` 档

服务器固定 `EAW_EMBED_PROVIDER=remote` + `EAW_RERANK_PROVIDER=remote`，2C2G 只承载
FastAPI + PostgreSQL + pgvector，模型算力全在阿里云百炼侧。
估算内存（**未实测，期四实测时校准**）：后端进程 + PG 约 400–500 MB，对 1180 MB 可用量有余量。
D-011.3 那句"prod 走百炼 API"由此从"建议"变成"唯一路径"。

### D-012.4 `remote` 档的阈值必须实测标定

D-011.4 的 **0.5 只对本地 `bge-reranker` 有效**，不能挪给百炼精排（`garment-ai-ops` 就这么翻的车）。
服务器既然真用 `remote`，它就必须有自己的阈值。做法：拿到 key 后用同一套 20 题探针重扫一遍，
配置支持按档各存一个（现在是单个 `EAW_KB_ANSWER_MIN_SCORE`）。**key 到位前不标、不猜。**

### D-012.5 `off` 与精排失败改 fail-closed

**改的段落**：`app/kb/search.py` 的判拒分支。
**之前**：`rerank=off` 或运行期 `rerank_failed` 时落到 `elif best.score <= 0`，只要有一个字符二元组
重叠就出断言式回答——等于把拒答护栏撤掉，而且网络抖动就能触发。
**现在**：拿不到精排分就拒（`reason="rerank_unavailable"`），只列候选、不给"根据……："式的结论。
拒答是安全属性，**降级方向必须是更保守**。

**落地**（2026-11-30）：`app/kb/search.py` 改成"有没有可信精排分"一个开关 `gated`，没分数就返回候选 +
拒答；reason 用 `rerank_unavailable`（配了精排但失败）/ `no_reranker`（本来就没配），前端
`KB_REJECT_LABEL` 两种都给中文。实测：用 `EAW_RERANK_PROVIDER=off` 另起 8001 后提问，返回
`rejected=True reason=no_reranker hits=5 answer=无 degraded=['no_reranker']`。

### D-012.6 provider 指纹 + 3×3 矩阵测试

**改的段落**：`kb_chunk.embedding_model` 的写入与召回过滤条件。
**之前**：只存模型名（`bge-m3`），召回按 `embedding_model == 当前模型名` 过滤。
换档后旧块**静默消失**（用户看到"知识库里没有相关内容"，不是"请重灌"）；同名不同源时反而会混算。
**现在**：存成 `local:bge-m3` / `remote:text-embedding-v3`；不匹配时给出明确提示。
同时补测试：`local/remote/off` 两维 9 格 + `vector_failed` / `rerank_failed` 两条降级路径。
现状是搜索层只有 `local + local` 一条路径有用例。
**服务器因此必须重灌向量**（指纹不同），不能把本地库拷上去——这一点写进期四清单。

**落地**（2026-11-30）：

- `kb/embedding.py` 新增 `provider_fingerprint()` = `kind:name`；`EmbeddingProvider` 协议加只读属性
  `kind`（写成属性才能让 `kind: Final = "local"` 满足协议，mypy strict 下才过）。
- `services/kb.py` 回写 `embedding_model = fingerprint`，顺手补 `embedded_at`（这一列建表就有，之前从没写过）。
- `search.py` 召回按指纹过滤；空召回时再数一次"别的指纹的块"，有就报 `provider_mismatch`。
  另新增 `_stale_vector_count()`，代价只在"没搜到"时付。
- 测试：新增 `test_provider_matrix`（`local/remote/off` × 3 = 9 格）+ `vector_failed` /
  `rerank_failed` / `provider_mismatch` 三条降级。`test_kb_search.py` 从 6 个用例涨到 18 个，
  全库 168 → **180**。
- 实测：把库里 42 块指纹改成 `remote:text-embedding-v3` 后提问 → `rejected=True reason=provider_mismatch
  hits=0`；改回 `local:bge-m3` 立刻恢复 `rejected=False top=0.9786`。重灌后 42 块全部带指纹与
  `embedded_at`。

### D-012.7 不动的部分

工时三档 **570 / 700 / 900 不改**：期四实际投入下降，但总预算是三档之和的算术结果，
单改一项会让 §7「各期下限之和 565h，乐观值不得低于此数」失效。等 3B 结束后按实际工时统一重估。

---

## D-013 CRM 落地：三张表、公海一个布尔、回收靠 advisory lock（2026-11-30）

**触发**：3A-2 施工。plan §3.1 已把 `crm_customer` / `crm_follow` / `crm_daily_report`
定为「对等实现」（18 / 9 / 13 列），字段清单在这里定稿。

### D-013.1 砍掉参照项目的四个 AI 字段（红线相关）

参照项目在 CRM 表里直接存模型输出：`crm_customer.intention_score` / `ai_analysis`、
`crm_follow.ai_suggest`、`crm_daily_report.ai_auto_content`。
**这四个字段一个都不做**——按 §1.8「AI 产出只能落 `ai_draft`」，把打分和话术写进业务表
就是 AI 直写业务表。列数因此从 18 / 9 / 13 变成 14 / 7 / 10（不含通用列）。
真要做"AI 意向评分"，走草稿 + 人工确认，另立一条。

### D-013.2 也一样不做物理删除

参照有 `DELETE /crm/customer/:id`。客户下面挂着跟进记录，删了就断链，而"不想要了"这个需求
用公海就能满足。**没有删除接口、没有 `deleted_at`**，只有 `is_public`。

### D-013.3 公海 = 一个布尔 + 一条 CHECK，不建池子表

**之前**：参照用 `is_public tinyint` + `owner_user_id=0` 表示公海（0 是个假用户）。
**现在**：`is_public boolean` + `owner_user_id` 可空，并加约束
`CHECK (is_public OR owner_user_id IS NOT NULL)`——公海不能有归属，私海必须有归属。
不建 `crm_public_pool` 表：客户可能在两边搬来搬去，一张表放一个状态字段比两张表同步简单。

### D-013.4 认领是"先到先得"，不是"查到再改"

**之前**：参照 `claim()` 先 `find` 再 `update`，两个销售同时点会都成功。
**现在**：单条 `UPDATE ... WHERE id IN (...) AND is_public RETURNING id`，
影响行数就是结果；没抢到不报错，返回 `{claimed, skipped}`。前端提示
"认领 N 个，M 个已被别人抢走"。

### D-013.5 回收任务不引 APScheduler

只要"隔一阵跑一次"，`asyncio.Task` + 睡到下一轮就够，少一个依赖。
真正的并发保护在 SQL 侧：`pg_try_advisory_lock(8301)`，拿不到锁直接返回 `-1`（跳过），
plan §7 悲观档里点的"定时任务重复执行"由它兜住。
**顺手留了手工触发口** `POST /crm/public/recycle`：验收要能当场看到效果，不能等一小时。

### D-013.6 闲置起点取"最后一次动过的痕迹"

`COALESCE(last_follow_time, contact_time, created_at) < now() - N 天` → 进公海。
先用跟进时间，没有跟进就用建档时写的联系时间，再没有就看建档时间。
天数走配置 `EAW_CRM_PUBLIC_RECYCLE_DAYS`（默认 30），扫描间隔 `EAW_CRM_RECYCLE_INTERVAL_MINUTES`
（默认 60；设 0 关闭后台循环，测试与 CI 用）。

### D-013.7 菜单码与角色

新增四个码：`crm:customer` / `crm:public` / `crm:follow` / `crm:daily`，共 16 个。
销售角色从"只有 `workbench:todo`"变成这 5 个——**销售终于有活干了**，
也保住了 `test_user_without_menu_is_forbidden` 这个用例（它拿销售当"没有 kb:ask 的人"）。
采购角色不给 CRM 码：采购不该看客户。

### D-013.8 种子数据加四个客户

2 个在 sales01 名下（一个刚跟过、一个 40 天没动静），2 个在公海。
那个 40 天的就是**回收任务的演示对象**——跑一次回收它就该进公海，不用手改数据。

**表数影响**：19 张 → **22 张**。迁移 `0005`。

---

## D-014 销售订单落地：状态用英文枚举、下单不预占、出库靠行锁（2026-11-30）

**触发**：3B 施工。plan §3.1 把 `erp_order` 13 列 / `erp_order_item` 9 列定为「对等实现」。

### D-014.1 状态是自己定的英文枚举，不抄参照的中文默认值

**之前**：参照 `order_status` 默认值是 `'待审核'`，状态值直接存中文。
**现在**：`draft / confirmed / shipped / cancelled` + CHECK 约束，中文文案放 `ORDER_LABELS` 给前端。
中文进 DDL 的代价是"改个文案就得写迁移"，而且排序、索引、日志全跟着倒霉。

### D-014.2 下单不预占库存（`reserved_num` 仍是 P1）

plan §4.2 把"下单预占 → 出库实扣"标成 P1。P0 就走 `draft → confirmed → shipped`，
**出库那一刻才扣 `md_item.stock_num`**。代价是确认单可能超卖，兜底在出库时的库存校验上：
不够就整单不落，并说清是哪个物料差多少。

### D-014.3 出库是行锁 + 整单失败

**之前**：没有出库路径。
**现在**：`ship_order()` 逐行 `SELECT ... FOR UPDATE` 锁物料，逐行校验 `stock_num >= qty`，
全部通过才写流水、才置 `shipped`；任何一行不够就抛错，**前面已经扣的不提交**（同一事务回滚）。
两个人同时出库同一物料，第二个会在锁上等，等到之后读到的就是扣减后的库存。

### D-014.4 出库跨部门可见，列表不跨

销售只能看自己的单（`data_scope=本人`），但仓库要能给**所有销售**发货，
所以出库单独一个菜单码 `so:ship`，`pending-ship` 列表与 `ship_order()` **跳过数据范围**，
只按状态过滤。仓管点"订单列表"仍然看不到别人的单——两个视角，两套口径，都写在代码注释里。

### D-014.5 经营日报不建表

聚合查询：当日新单数/金额、当日出库数/金额、待出库数、低库存数，加当日订单明细列表。
日报是"看当下"，存快照会成为负担（谁也不知道要不要回补、按谁的时区回补）。

### D-014.6 列数与快照字段

`so_order` **14 列**（比参照多一个 `dept_id`）：数据范围收口要用它，
否则"本部门"口径的账号一碰订单就 `ValueError`（`apply_scope` 要求提供 `dept_field`）。
`customer_name` / `item_name` 存**下单时的快照**：客户或物料改名，历史单还是当时那个名字。

### D-014.7 种子给一张「已确认」的演示单

`SO-20261130-0001` / 张伟 / **2157.00** / IT-001 ×10 + IT-002 ×5，状态直接置 `confirmed`，
用 `wh01` 登录就能演"出库扣库存"。销售价取**采购价 × 2**，写死在种子里，明确注释"不是业务规则"。

**表数影响**：22 张 → **24 张**。迁移 `0006`（另建序列 `seq_so_order_no`）。

---

## D-015 演示数据重置脚本，`kb_reseed` 从 `.scratch/` 提到 `scripts/`（2026-11-30）

**触发**：3B 施工时发现两个"记了档但没修"的窟窿。

### D-015.1 `app.seed` 只补缺，不重置

**之前**：跑完 `pytest`，残留的销售单和扣过的库存不会被种子修掉；
`_seed_sales_order` 见"已有订单"还会直接跳过。想恢复演示状态得手工抄一段
TRUNCATE 23 张表 + 4 个序列的 SQL——那段 SQL 只存在于终端历史里，仓库里没有。
**现在**：`backend/scripts/reset_demo.py`，一条命令做三件事：
`TRUNCATE`（表清单**从 `Base.metadata` 读**，加表自动跟上）→ 序列归 1 → 灌种子。
`EAW_APP_ENV=prod` 时拒跑，无 `--yes` 只提示不动手。

### D-015.2 知识库重灌脚本在 `.scratch/` 里，被 gitignore

**之前**：`kb_reseed.py` 放在 `backend/.scratch/`（该目录被忽略），
**新 clone 无法重建知识库**——问答页会全拒答，而 README 里只有 `app.seed`。
**现在**：提到 `backend/scripts/kb_reseed.py`，进 Git；加 `--base` 参数（换个端口也能跑）；
两个脚本都自带 `sys.path` 修正，不再需要 `$env:PYTHONPATH`。

### D-015.3 那个"靠种子当反例"的用例改成自建账号

**之前**：`test_user_without_menu_is_forbidden` 拿 `sales01` 当"没有 kb:ask 的人"，
本质依赖"销售恰好没有这个码"——加 CRM 时给它补了 `kb:ask`，这条就从 403 变 200。
**现在**：用例自己插一个只有 `workbench:todo` 的 `nokb01` 账号，种子怎么改都不影响它。

---

## D-016 3C 落地：工单一次入库、分权真进 Principal、分利基数用订单金额（2026-12-01）

**触发**：3C 施工。plan §3.1 把 `prod_work_order` / `partner_*`（4 张）/ `partner_risk`→`biz_risk`
/ `agent_task` / `agent_exec_log` / `sys_notice` 定为「对等实现 / 独立设计」。
三处口径（分利基数、合伙人 tab 数、完工入库是否分批）**已与用户确认**，其余为实现级取舍。

### D-016.1 工单完工入库只给一次机会

**之前**：参照的 `stockIn()` 没有任何幂等保护——按钮点几次，库存就加几次。
**现在**：一次全量入库，`finish_num` 就是**实际入库量**（允许 ≤ 计划量，少产了也是事实），
写一条 `inv_movement(ref_type='prod_work_order', ref_item_id=工单 id, type='in')`；
现成的 `UNIQUE(ref_type, ref_item_id, type)` 就是闸，第二次点必然撞约束 → 409。
分批入库需要一张批次表承接多条流水，属范围级改动 → 进 `candidates.md`。

### D-016.2 工单状态是英文枚举

`pending / in_progress / done / cancelled` + CHECK；中文文案给前端（同 D-014.1 的理由）。
`pending → in_progress → done`，`pending / in_progress → cancelled`，`done / cancelled` 是终态。
`complete` 允许从 `pending` 直接跳到 `done`（小单不排产直接做完是常事）。

### D-016.3 合伙人分权是真生效的，不是配置页摆设

**之前**：参照把 `partner_config.menu_codes` / `data_scope` 存进库，**鉴权从不读**。
**现在**：`enable=1` 的合伙人配置在建立 `Principal` 时并入——
`menu_codes` 求并集，`data_scope` 取 `max(角色, 合伙人)`。
可以被测出来：给一个只有 `workbench:todo` 的人加一条配置，进不去的页面变成能进。
`sys_user.is_partner` 跟着 `enable` 同步，避免两处口径打架。

### D-016.4 分利基数 = 订单金额（简化口径）

`base = so_order.total_amount`，`settle_amount = round(base × ratio / 100, 2)`。
**不拿 `purchase_price` 估毛利**：采购价会变、不含人工与运费，算出来的"毛利"站不住脚。
页面与文档都标「简化口径，非会计口径」——宁可说清口径窄，不给一个假精确的数。

### D-016.5 分利两条触发口，都不静默跳过

- 订单**出库**后自动核算（`settle_type='order'`，对象 = 订单归属人）
- **业绩台账**保存后自动核算（`settle_type='performance'`）

没有规则 / 基数低于 `min_amount` / 对象不是启用中的合伙人 → **不生成流水，但要返回跳过原因**，
页面上能看出「这条为什么没算」。参照是 `return` 了事，等于把账算没也不吭声。

### D-016.6 分利幂等靠两个部分唯一索引

`UNIQUE(enterprise_id, settle_type, order_id) WHERE order_id IS NOT NULL`，
`UNIQUE(enterprise_id, settle_type, performance_id) WHERE performance_id IS NOT NULL`。
参照只靠"先查一次再插"，并发下会双写；索引是最后一道闸。

### D-016.7 `biz_risk` 用 fingerprint 去重，处置入口只有一个

`fingerprint = source:biz_type:biz_id` + `UNIQUE(enterprise_id, fingerprint)`。
扫描器每次跑**只补充没有 open 记录的**：已经处置过的不再生成，
否则"每天新增一条同样的到期提醒"会把待办中心淹掉。
风险只出现在待办中心，合伙人页不做第五个 tab（plan 附录 A 的口径）。

### D-016.8 智能体定时用 `daily_at`，不引 cron 表达式

参照用 Quartz 六段 cron，要自己写解析器、还要处理时区与漏跑。
我们用 `trigger_type = manual | daily` + `daily_at TIME`：
后台循环每分钟看一眼"当前 HH:MM 命中且今天没跑过"。够演示、能测、零依赖。
高级智能体 / 节点编排仍是期四的事，且**不做 DAG**。

### D-016.9 模型只写文案，判定全在规则

四个模板（风险巡检 / 库存体检 / 跟进提醒 / 订单停滞）的**查询与计数全部在服务层用规则算**；
模型（`app/ai/gateway.py`）只拿算好的事实摘要，吐回一段人话。
模型输出落 `agent_exec_log.output` 与 `sys_notice.content`，**不进任何业务表**。
无 key 时网关降级返回 `None`，消息照发（用规则生成的文案），`provider=rule` 记进执行日志。

### D-016.10 站内消息 3C 只做铃铛

`sys_notice` + 四个接口（列表 / 未读数 / 单条已读 / 全部已读）+ 顶栏铃铛。
完整"消息中心"菜单页按 plan 附录 A 排在期四——3C 不提前做整页。

### D-016.11 菜单码 19 → 25

新增 `prod:workorder` / `partner:config` / `partner:rule` / `partner:performance` /
`partner:settle` / `agent:task`。
仓管多拿 `prod:workorder`（完工入库和收货、出库一样是仓库动作）；
销售（`sales01` 同时是业务合伙人）多拿 `partner:performance` + `partner:settle`。
**改种子前先确认没有用例依赖"销售恰好没有某个码"**（D-013 的教训）——已核过，无。

### D-016.12 表数口径统一

**23 张业务表 → 32 张**（迁移 `0007` / `0008` / `0009`）。
此前 AGENTS §4 与 STATUS 写的"24 张表"把 `alembic_version` 也数进去了
（19→22→24 与 18/21/23 张业务表逐一对应，能对上）。
从这条起，文档里的张数**一律指业务表**，不再混入 `alembic_version`。

### D-016.13 种子数据

- `prod_work_order`：`WO-<当日>-0001`，IT-005（三相异步电机）×5，`pending`，留给"完工入库"演示
- `partner_config`：`sales01` 业务合伙人 / 本人 / 默认比例 5% / `menu_codes` 空（**不改他现有权限**）
- `partner_settle_rule`：`sales01` 两条——`order` 5%、`performance` 10%（两个模式比例不同，能看出区别）
- `agent_task`：两条——风险巡检（08:00）、跟进提醒（09:00）
- `sys_notice` 不预置：消息由"执行一次智能体任务"现场产生，演示时看得到铃铛红点

### D-016.14 前端路由支持"任一菜单码命中"

合伙人页是**一个页面 4 个 tab，每个 tab 一个菜单码**。原来的 `meta.menu` 只能写一个码，
写 `partner:config` 会让只拿 `partner:performance` 的人整页都进不去。

**之前**：`filterRoutesByMenus` 只认单码 `meta.menu`。
**现在**：新增 `meta.menus?: string[]`，**任一命中即可**进路由；页面内部再按码逐个显隐 tab。
`meta.menu` 保留不动，其他页面不受影响。

### D-016.15 AI 场景表加一条 `agent_digest`

原来 4 个场景都是"用户提问 → 模型回答"。智能体晨报是另一种：**规则已经算完了，
模型只负责说人话**。所以新场景 `agent_digest` 的 `SCENE_TOOLS` 是**空元组**——
它连一个工具都调不了，从注册表层面就断了"让模型自己去查"的路。
这也是红线 §1.10（工具策略由服务端定）在场景层的体现。

### D-016.16 智能体定时判断踩到时区坑（第二次）

`agent_task.last_run_at` 存 UTC，`due_tasks()` 收到的 `now` 是业务时区的本地时间。
第一版直接拿 `last_run_at.date() == now.date()` 比：东八区 08:00 跑完之后 UTC 还是前一天，
**同一天会被重复触发**。修法与经营日报那条一致——比较前先 `astimezone(业务时区)`。

这是本期第二个时区 bug（第一个在 `phase3.md` 第六段第 3 条）。两次都是"跨日边界"，
两次都是靠测试里的**固定入参**发现的，不是靠跑一遍。

---

## D-017 期三门槛收尾：把「两人同时」改成能验的措辞（2026-12-01）

**触发**：期三还剩 `phase3.md` 门槛里两条没勾。落勾之前发现第一条**照字面验不出来**，
所以先改措辞再勾——这是本条目存在的唯一原因。

### D-017.1 改的段落：`phase3.md` 门槛第 2 条

**之前**：
```
- [ ] 并发保护可见：两人同时改同一张单，后手拿到 409 且页面有明确提示
```

**现在**：
```
- [x] 并发保护可见：同一张单被人先改过之后，后手带旧 version 的操作拿到 409、提示是人话、
      抽屉自动刷新到最新版本；并发安全本身由 get_request(for_update=True) 的行锁保证
      （代码可指认，本栈无法用用例复现"真交错"，理由见 D-017.2）
```

**为什么改**：原文把三件事焊在一句话里——后端乐观锁、前端文案、**真并发交错**。
前两件能验，第三件在本项目的测试栈上验不了（D-017.2）。焊着的结果是这条门槛从
2026-11-29 一直挂到今天：五段子期每段都在勾任务，没人回头碰门槛。
以后门槛只写"能拿证据的那部分"，验不了的单独说明，不要再塞进同一条。

### D-017.2 「真并发」写不成用例（已实测，不是猜）

新加 `test_two_sessions_submit_same_version_only_one_takes_effect`，
两个会话 `asyncio.gather` 同时提交同一 version，断言一成一败、版本只前进一次。

**为了确认它有没有牙，做了变异实验**：临时把 `get_request()` 里的 `with_for_update()`
摘掉（`if for_update and False:`），重跑——**用例照样通过**。实验完 `git checkout` 回滚。

为什么过：`submit_request()` **先判状态再判版本**，而本地库的提交比两条请求的交叠窗口快，
第二个事务读到的已经是 `pending`，被状态检查拦下。于是"顺序请求"和"真并发"得到同一个
`[200, 409]`，用例区分不了。

**结论**：并发安全靠 `FOR UPDATE` 把第二个事务串行化，只能靠**代码指认 + 评审**，
本栈证不了。用例保留作**结果不变量**哨兵（不能两个都成功、版本不能跳两格），
但 docstring 里明说"这条不是真并发用例，别当它是"，且把变异实验的结论写了进去。
真正要证交错，得引入可控的暂停点（测试钩子）或换成多进程压测——都超出本次范围，
已进 `candidates.md`。

### D-017.3 版本冲突的文案在 UI 上不可达

`src/api/purchase/index.ts` 导出了 `updateRequestApi`，但**全项目没有一处调用**——
没有「编辑草稿」入口。而所有 UI 动作（提交/取消/退回/通过/驳回）都同时改状态，
`_check_version()` 又排在状态检查之后，所以页面上能拿到的 409 永远是
「只有草稿可以提交审批」，不是「单据已变化（当前版本 N，你提交的是 M）」。

两句都是 409、都成立，**本期不改业务逻辑**（那是期一的代码，且改判定顺序会让
"重复提交一张已提交的单"得到更绕的提示）。等真做了「编辑草稿」，版本文案自然会被用到。

### D-017.4 越权那条用自建账号验，`sales01` 不行

`sales01` 没有 `purchase:request`，连任何一张采购申请详情都打不开，只能验到
"菜单里没有审批"这一半；`buyer01` 两个码都有。种子四个账号**没有一个**
符合"能看详情、没有 `purchase:approve`"。

做法：`.scratch/make_reqonly.py` 走 `/org/roles` + `/org/users` 造 `reqonly01`
（`workbench:todo` + `purchase:request`，采购部、数据范围本部门）。
和 D-015.3 里"用自建账号当反例"是同一套路数——不靠种子恰好缺某个码。
（`/org/roles` 返回的是**数组**，`/org/users` 才是分页对象，脚本第一版在这里踩了一下。）

### D-017.5 Toast 抓不到图，证据方式换掉

`ElMessage` 3 秒自动消失，而工具每次往返比 3 秒长。三次尝试（含"点一次 + 立刻截图"）
都没抢到，「409 提示是人话」这一条**没有截图**。

改用两份可核的证据：① 409 的响应体原文
`{"code":"CONFLICT","message":"只有草稿可以提交审批；被驳回的单据请先「退回草稿」"}`；
② `conflict-409.png`：抽屉在 409 之后被 `refreshDetail()` 自动刷到 v1/待审批。
**不假装截到了**——这条如果以后再验，得先把 `ElMessage` 的 duration 调长或换个能截的宿主。

### D-017.6 表数 / 菜单码 / 测试数

不动：**32 张业务表**、**25 个菜单码**；测试 **257 → 258**（只加一条用例）。

---

## D-018 · 期四 4A：系统配置 + 操作日志（2026-12-01）

`plan.md` 未改：这两张表本来就在 §3.1 的清单里（`sys_config` 6 字段 / `sys_oper_log` 14 字段，
处置都是"对等实现"）。本条只记**实现口径**，因为有几处口径是我定的，不写下来下一个人会问"为什么"。

### D-018.1 配置表只放业务参数，密钥一律留 `.env`

`sys_config` 有 `config_key / name / config_value / value_type / group_code / remark / updated_by`
（+ `enterprise_id` / 时间戳）。**没有** `secret_key`、数据库口令、模型 API key。

理由：能读这张表的人就能读全部配置。把密钥搬进库，等于从一个"要拿到 `.env` 文件"的门槛，
降成"有个只读数据库账号就行"。而且密钥进库就得做加密存储、轮换、审计三件套，期四没这个预算。

配套：**模型配置页只读回显**（`GET /settings/runtime` 照 `settings` 读）。
不做"页面改 provider"——`settings` 已经是一个真相来源，再加一个库里的就会打架：
改完要不要重启？缓存多久？两处不一致时听谁的？**只读回显 + 改 `.env` 重启**是这版最省心的边界。

### D-018.2 种子 5 条，只有 2 条真生效，另 3 条明写"预留"

| 键 | 类型 | 谁在读 |
|---|---|---|
| `purchase.approval_threshold` | decimal 5000 | `services/purchase.py`（建单/改单）、`services/draft.py`（草稿确认建单） |
| `demo.banner` | str 空 | `GET /api/v1/settings/banner` → 工作台顶部绿条 |
| `kb.reject_threshold` | decimal 0.5 | **没人读**，备注写「预留：4C 才接到检索链路」 |
| `stock.warn_ratio` | decimal 1.0 | **没人读**，备注写「预留：4C 做预警规则时接入」 |
| `system.list_page_size` | int 20 | **没人读**，备注写「预留：前端各页仍用自己的默认值」 |

种"看起来有用"的键是另一种假实现：等真去改的时候才发现改了没反应。
页面在 `remark` 里出现「预留」二字时挂黄色 tag，一眼能看出哪些是真的。

### D-018.3 审批门槛从常量改成"读库、默认在代码里"

- **之前**：`APPROVAL_SECOND_LEVEL_THRESHOLD = Decimal("5000")`（`models/purchase.py` 的常量），
  三处直接比大小。
- **现在**：`services/purchase.approval_threshold(session)` 读 `sys_config`，
  读不到（新库 / 种子没跑 / 行被删）就退回那个常量。

**默认值必须在代码里**：配置表空着不该让建单报 500。缓存 60 秒 + 写配置时清缓存，
所以同一进程里"改完下一次请求就生效"。

### D-018.4 操作日志：中间件写，业务只补一句话

- **只记写操作**（POST/PUT/PATCH/DELETE）：GET 访问日志里已有，重复记只是让表变大。
  跳过 `/healthz` `/readyz` 与 `/api/v1/auth/refresh`（静默续期每次开页面都触发）。
- **响应之后写**，独立 `session_scope()`：日志插入失败只记 warning，绝不影响业务响应。
  对应地，`sys_oper_log` **不设外键**——`user_id=0` 表示未认证请求（登录失败、过期令牌也要留痕）。
- **谁来告诉它"改了啥"**：`core/audit.set_detail(request, "5000 → 100")`。
  这里有个坑值得记：一开始想用 **contextvar**，但 `BaseHTTPMiddleware` 把下游应用跑在子任务里，
  子任务 `set` 的 contextvar **不会**回流给中间件（拿到的是上下文副本）。改用 `scope["state"]`，
  同一个 dict 跨任务共享，实测能取到。用例 `test_update_writes_detail_into_oper_log` 守住这条。
- **谁在操作**：`get_principal()` 里 `audit.set_actor()` 塞进同一个 `scope["state"]`。
  顺带解释了为什么登录那一行的"操作人"是空的：login 接口还没走 `get_principal`。
- `detail` 过 `logging.redact()` 再截断 2000 字；用例 `test_detail_is_redacted_and_truncated` 守住。

### D-018.5 菜单码 25 → 27，两个码分开

`system:config`（参数配置，含模型与环境回显）与 `system:log`（操作日志）**不合成一个**：
合成之后要么谁都看不到日志，要么"能改配置"顺手把全公司操作记录也放开了。
页面也拆成两个路由（`/settings/configs`、`/settings/logs`），而不是一个页面两个 tab——
路由级权限比 tab 级 `v-if` 可靠：直接输 URL 也进不去。

`banner` 接口**不要菜单码**：工作台人人能进，一句文案不该因为权限而空着。

### D-018.6 表数 / 菜单码 / 测试数（4A）

- 业务表 **32 → 34**（`sys_config`、`sys_oper_log`）；`tests/conftest.py` 的 `_ALL_TABLES` 同步 +
  说明"操作日志每个写请求都会插一条，不清会把上一个用例的日志漂到下一个用例"。
- 菜单码 **25 → 27**。
- 测试 **258 → 270**（新增 `tests/test_settings.py` 12 条）。
- 配置缓存跨用例必须清（`_reset_all_tables` 末尾 `clear_config_cache()`）：
  否则上一个用例改的门槛会漂到下一个用例——这类"进程内缓存 + 每个用例清库"的组合最容易出鬼。

### D-018.7 已知没做到的

400 的 Toast 没截到图（同 D-017.5）：`ElMessage` 3 秒消失，工具往返比它长。
文案由用例断言（「列表默认分页大小」必须是整数，收到「abc」），不假装截到。

---

## D-019 · 期四 4B：智能体搭建（2026-12-01）

`plan.md` 未改：`agent_config`（参照 simple 17 + advanced 15 合并）与 `agent_exec_record`（12 字段）
本来就在 §3.1 的清单里。本条记实现口径，尤其是"高级形态为什么不是 DAG"。

### D-019.1 高级 = 固定链（JSONB 有序清单），不是节点表

- `agent_config.chain` = `[{"tool": "query_stock", "args": {"below_safety": true}}, ...]`
- 执行：按数组顺序跑，**每步的参数写死在库里**；某一步失败就停（唯一控制流）。
- 没有条件分支、没有环、没有并行，所以不是 DAG，也不需要 `agent_advanced_node` 那张表。
  参照项目那张节点表**它自己也不执行**——抄过来只会得到一个"能存不能跑"的编辑器。

代价说清楚：想表达"如果 A 有库存就跳过 B"这种逻辑，现在做不到，得写一个新工具。
这个代价是**故意的**——真需要编排时应该立项做 DAG，而不是让一张 JSONB 慢慢长出图灵完备性。

### D-019.2 `agent_exec_record` 与 `agent_exec_log` 不合并

| 表 | 谁写 | 一行是什么 |
|---|---|---|
| `agent_exec_log` | `services/agent.py`（定时任务） | 某次定时任务跑的日志，`task_id` 关联 |
| `agent_exec_record` | `services/agent_build.py`（试跑） | 某次试跑的完整记录，`steps` JSONB 带每步工具/参数/耗时/摘要 |

合并的坏处是"定时跑的"和"人点的"混在同一列里：`last_run_at` 那套周期逻辑会跟着脏。
两张表各自的 CHECK、索引也更简单。**冗余 `config_name`** 是有意的：配置改名或删掉之后，
历史记录还要看得懂当时跑的是谁。

### D-019.3 新增一个场景 `agent_build`，工具清单仍由服务端定

`Scene.AGENT_BUILD` 的白名单 = 4 个只读工具（`query_stock` / `query_supplier` /
`query_price_history` / `query_pending_requests`），**两个草稿工具不在里面**：
建单必须走"草稿 → 人工确认"那条协议，搭建页不该成为绕开它的捷径。

场景加在 `app/ai/scenes.py`（代码里），前端只能传枚举——不能传工具名集合。
执行统一走 `registry.invoke(name, args, ctx, scene=Scene.AGENT_BUILD)`：
未注册 / 没菜单码 / `write` 档照样被拒，**库里被手改也变不成写入通道**。

与"AI 助手"的区别值得记一笔：

- 助手：模型在允许的工具里**自己挑**，边挑边跑（多轮 tool calling）；
- 搭建页：工具**人在页面上勾**、顺序固定，模型只写最后那段话，`gateway.chat` 不传 `tools`。

### D-019.4 前端：一个 Builder + 两个薄壳，三个路由

`views/Agent/Builder.vue` 是共用实现（`props.mode`），`Simple.vue` / `Advanced.vue` 各 8 行壳。
**不把同一个组件挂到两条路由上**：模板 Layout 不按 path 加 key，同组件在两条路由间切换时
实例会被复用，抽屉、分页、编辑中的表单会串到另一条路由上。

菜单码两个（`agent:build` 管前两页、`agent:record` 只管记录页），路由三个：

- `/agent/simple`、`/agent/advanced` → `agent:build`
- `/agent/records` → `agent:record`

### D-019.5 表数 / 菜单码 / 测试数（4B）

- 业务表 **34 → 36**（`agent_config`、`agent_exec_record`）；`reset_demo` 现在打印 **36 张表**。
- 菜单码 **27 → 29**。
- 测试 **270 → 285**（新增 `tests/test_agent_build.py` 15 条，含一条参数化）。

### D-019.6 已知没做到的

400 / 「步骤参数必须是合法 JSON」的 Toast 没截到（同 D-017.5 / D-018.7）。
可用性靠两处兜：后端用例断言文案；前端在 `save()` 里先 `JSON.parse` 再提交，
写错 JSON 当场提示、不发请求。

---

## D-020 · 期四 4C-1：库存预警台账 + 问答历史（2026-12-01）

### D-020.1 **`kb_doc_version` 决定不做**（与 plan §3.1 的偏离，写清楚）

`plan.md` §3.1 把它列为"对等实现"（10 字段）。做到 4C 时先读了现有实现：

- 版本历史**已经存在**：`kb_document` 有 `UNIQUE(enterprise_id, title, version)` 与 `is_current`，
  同名重传就是一个新行、旧行置 `is_current=false`；
- 而且**有现成接口**：`GET /kb/documents/{id}/versions` 与 `POST /kb/documents/{id}/restore`
  （3A-1 做的，真机验过回滚）；
- 检索只认 `is_current`（`kb/search.py`），所以旧版不会混进问答。

再建一张 `kb_doc_version` 就是**同一事实两份存储**：回滚时既要改 `kb_document.is_current`、
又要同步版本表，漏一处就出现"文档说 v3、版本表说 v2"。
这正是 4A 种子里"看起来有用、实际没人读"的另一种形态，比空表更糟——它会引诱后来者去维护它。

**结论：不做这张表，表数目标 39 → 实际 38。** 如果将来要"版本备注 / 谁在什么时候上传的"
这类**增量信息**，那时再加列或加表都行；现在没有这个需求。

（这条同时解释了为什么 STATUS 里写"期四剩 1 张表就是它，决定不做"。）

### D-020.2 库存预警：台账，不是规则表

- 规则只有一条，而且早就存在：`md_item.safety_stock × sys_config.stock.warn_ratio`。
  再建"预警规则表"就会出现"物料上有安全库存、规则表里又有阈值"的双真相。
- `inv_stock_warn` 存**扫描结果**：`stock_num / safety_stock / threshold / gap_qty / level / status`，
  `status='open'` 时同物料只允许一条（**部分唯一索引** `WHERE status='open'`），
  恢复后 `closed` + `closed_at`，行不删。
- 与 `biz_risk` 的分工：`biz_risk` 是待办中心的风险项（要人点"已处理"），
  这张表自动开自动关（不需要人处理）。两者都由 `risk.collect()` 的同一份事实驱动，但状态机不同，
  所以不合并。
- **4A 的「预留」配置在这里兑现**：`stock.warn_ratio` 以前改了没反应，现在是一个真被读的参数，
  种子里那句"预留"已改成"4C 已接通"。用例 `test_ratio_from_config_drives_the_threshold` 守住。
- `/inv/low-stock` 也改成同一口径（安全库存 × 系数）：工作台说"2 个要补"、台账说"3 个"这种
  两个页面各说各的，是最容易在演示时被问住的地方。
  `biz_risk` 的库存风险项**不动**（3C 已验证过的行为，4C 不顺手改别人的口径）。

### D-020.3 问答历史：拒答也记，只给本人看

- 写入口只在 `/kb/ask` 成功之后一处（`services/kb_history.record()`，不 commit，跟调用方一起提交）；
- **拒答也记**：`rejected=true, reason=no_hits|low_score, hit_count=0`——"问过但没答案"正是要复盘的问题；
- `hits` 只存 `chunk_id / doc_id / title / section_path / score`，**不存原文**：
  原文在 `kb_chunk` 里，按 id 回查，同一段话不在两处存；
- 只给本人看：`user_id` 进 WHERE，不做"管理员看全员"——问答里有报价与制度原文，多一个口子就多一次解释；
- 前端在问答页加「我的提问记录」抽屉，点一条把问题填回输入框（已答的会重问一次，
  因为答案可能已过期——不缓存答案，避免"看到一个月的旧回答"）。

### D-020.4 表数 / 菜单码 / 测试数（4C-1）

- 业务表 **36 → 38**（`inv_stock_warn`、`kb_chat_history`）；`reset_demo` 现在打印 **38 张表**。
- 菜单码 **29 → 30**（`inv:warn`；问答历史复用 `kb:ask`，不新开码）。
- 测试 **285 → 295**（`tests/test_stock_warn.py` 6 条 + `tests/test_kb_history.py` 4 条）。

---

## D-021 · 期四 4C-2：消息中心整页 + 批量导入导出（2026-12-02）

`plan.md` §1.3 与 §期四 都写着这次要做两件事：消息中心、批量导入导出（最小版，客户 + 物料两个模板）。
下面每条都是**实现前就定下、并且会留在代码注释里的口径**，不是事后补的理由。

### D-021.1 格式用 CSV，不引 `openpyxl`

`plan.md` §1.3 点名导入要处理"解析、编码、错误行报告、权限、公式注入、大小限制、失败策略"六件事，
但没规定文件格式。选 **CSV（UTF-8，写文件时带 BOM）**：

- 不新增依赖：`openpyxl` 要进 `pyproject.toml` + `uv.lock`，CI 也要跟着装；CSV 用标准库 `csv`；
- Excel 双击能开：BOM 就是为这件事加的（不带 BOM 的中文 CSV 在 Excel 里是乱码，这类问题会在演示现场出现）；
- 编码容错：先 `utf-8-sig`，失败退 `gb18030`——中文 Windows 上 Excel「另存为 CSV」默认就是 GBK，
  逼用户另存 UTF-8 是多一道没人会做的手续。两种都解不开才 400 并明确告诉用户怎么办；
- 代价：`xlsx` 的多 sheet、单元格格式、日期类型都没有。**这属于"最小版"的边界**，
  真要做（比如财务要带公式的表）另立一项，别顺手在导入里加。

### D-021.2 失败策略：整批全有或全无

一行不合法就**一条都不写**，把错误行全数回给用户改完重传。

- 半截数据的坏处比失败大：用户不知道哪几条进了库，只能逐条翻列表人工比；
- 这也让"导入"这件事的语义清楚：成功 = 文件里的每一行都在库里（或至少都合法），失败 = 库里没变化；
- 代价：2000 行里有 1 行错，得整批重传。所以错误清单要具体到**行号 + 列 + 原因**（见 D-021.3）。

### D-021.3 错误清单用 200 回，不用 400

`AppError` 支持 `details`，技术上可以 400 带 `details`。仍然选了 **200 + 结构化结果**：

- 前端拿到的是 `{total, imported, error_count, errors[]}`，"有没有写进去"由 `imported` 表达，
  不用去猜 400 是"文件格式不对"还是"某几行有问题"；
- 400 由拦截器统一弹一句 Toast，而错误清单要**在弹窗里留着一张表**（Toast 三秒消失，
  几十行错误根本看不清——AGENTS §6 #5 的老账）；
- 真正的 400 留给"文件本身就不对"：空文件、超 1 MB、超 2000 行、编码无法识别、
  表头缺列/多列/重复列。这些都不是"某一行的问题"，没有逐行清单的意义。

`errors` 只回前 50 条，**真实条数在 `error_count`**：两万行文件错一半时回两千条既没人看也没必要，
但摘要里必须说真话。

### D-021.4 消息中心放在"菜单外"

`plan.md` §1.3 与 §附录 A 的原话是"菜单外的消息中心"，所以：

- 路由放 `constantRouterMap`（`hidden: true, canTo: true`，和个人中心同款），**不加 `meta.menu`**；
- 侧栏不出现，入口只有顶栏铃铛的「查看全部」；
- 后端 `/notice` 从 3C 起就不设菜单码：消息是"登录用户看自己的东西"，越权由 `receive_user_id` 卡住。
  给它加一个码，反而要回答"谁不该看自己的消息"这个没有答案的问题。

跳业务（`biz_type` → 页面）**先查菜单码再跳**：没权限就把按钮置灰并写明原因，
不把人送进一个 404 或空白页。路径照 `router/index.ts` 抄，不凭记忆写。

### D-021.5 导入按钮放业务页，不单开"数据导入"页

`plan.md` §1.3 写的是"批量导入导出**随所属领域**验收"，所以：

- 客户的导入/导出在 `/crm/customers` 工具条，物料的在 `/inventory/stock`（全站 `/md/items` 只有它在用，
  没有独立的物料管理页）；
- **不新开菜单码**：客户跟 `crm:customer`、物料跟 `md:item`，接口层按 kind 判，同一个 `/io` 前缀三组接口；
- 两个页面都要判码显隐按钮：客户页准入是 `crm:customer` **或** `crm:public`，
  库存页准入是 `inv:stock`——不判就会出现"点下去 403"，这比按钮不显示更让人困惑。

### D-021.6 客户不判重，物料按编码判重

- 物料有业务主键 `code`（含独占约束 `UNIQUE(enterprise_id, code)`）：文件内重复、库里已存在都拦，
  并且**只报后出现的那行**（前面那行留着，用户能看出是哪一条重复）；
- 客户**没有**业务主键：`crm_customer` 只有 `customer_name`，同名客户确实可能是两家。
  硬按名字判重会把真客户挡在门外，所以**不判重**，探针里连续传两次就是 4 条——这是设计，不是 bug。
  真要去重，得先定"什么算同一个客户"（税号？电话？），那是一个业务决策，不塞进导入里。

### D-021.7 表数 / 菜单码 / 路由页 / 测试数（4C-2）

- 业务表 **38 不变**：这次不加表、不加迁移（消息用的 `sys_notice` 3C 就有了）；
- 菜单码 **30 不变**：消息中心不设码，导入导出跟所属域的码走；
- 路由页 **28 → 29**（`/notice/index`，`hidden`，不进侧栏）；
- 测试 **295 → 311**（新增 `tests/test_data_io.py` 16 条）。

### D-021.8 已知没做到的

- **导入结果表格没在浏览器里截到图**：浏览器工具驱动不了 OS 原生"选文件"对话框
  （`input[type=file]` 是隐藏元素，Playwright 的 `fill` 打不进去），
  界面这层只验证到"弹窗打开 + 规则说明 + 拖拽区"，接口行为用 `.scratch/io_probe.py`
  打同一接口验证（那次输出抄在 `phases/phase4.md` 的证据表里）。**不假装截到了。**
- 无权限时「去看关联单据」置灰的分支没截图：要造一条"收件人缺目标菜单码"的消息，
  库里现有消息的收件人都是 admin（全码）。逻辑三行，靠读代码与按钮 `disabled` 属性核过。
- `dry_run`（只校验不入库）没做，先记进 `candidates.md`。

---

## D-022 · 期四 4D-1：E2E 只做一条人工链，且不进 CI（2026-12-02）

`plan.md` §期四 写的是「E2E（Playwright）：登录 → 建申请 → 审批 → 收货 → AI 草稿 → 确认」。
真做的时候把范围收成一条：**登录 → 建申请 → 提交 → 审批 → 收货 → 回列表确认已收货**。

之前（plan 原话）：5 个环节，含 AI 草稿与确认。
现在：4 个业务环节（建/审/收/验），**不含 AI 草稿**，且**不进 CI**。

两条理由，都不是"省事"：

1. **AI 草稿那条链的确定性太差**：它要先触发助手、拿草稿、再点确认，
   中间隔着模型（哪怕降级到规则）。把它塞进 E2E，页面上一半的失败会是"模型这次抽风"，
   而真正想守的"界面选择器与流程没断"反而被噪音盖住。草稿确认协议已有 14 条用例
   （幂等 / 版本冲突 / 权限重验）与期二的真机证据，E2E 再跑一遍边际收益很低。
2. **不进 CI**：CI 里装 chromium 要 100+ MB、每次多 3~5 分钟，而本项目 CI 已经要跑
   迁移升/降级与 319 条用例。E2E 的用法是"发布前跑一次"：本地 15.4 s、
   部署环境 12.0 s（`EAW_E2E_BASE_URL=http://120.24.67.82:8080 pnpm e2e`）。
   进 CI 这件事记进 `candidates.md`，将来有并发构建额度再说。

写这条链时踩到的三个坑也记在这儿，免得下次重踩（细节见 `AGENTS.md` §5 #19）：

- 表格 `fixed="right"` 列会渲染两份，`getByRole` 先命中隐藏副本 → click 等到超时；
- 抽屉/弹窗打开时其余区域带 `aria-hidden`，`getByRole` 按可访问性树过滤 → 屏幕上看得到的按钮"不存在"；
- 提交/审批/收货都先弹 `ElMessageBox` 确认框，不点它操作根本没发出去，但界面不报错。

## D-023 · 期四 4D-2：部署形态（三容器 + 同源反代 + 演示开关）（2026-12-02）

`plan.md` §期四 只写「本地三容器可起」，没定细节。落地时定下这几条：

1. **容器划分**：`db`（pgvector/pg16）+ `api`（python:3.12-slim + uv）+ `web`（node 构建 → nginx）。
   api 镜像**只装运行期依赖**，不带 embed extra：服务器上向量化/精排走 remote 或 off，
   装了 sentence-transformers + torch 会让镜像从 100 MB 涨到 2 GB 以上，1.6 GB 内存也扛不住。
2. **端口只绑 `127.0.0.1`**（库与 api），公网只露 web。要连库就 `ssh -L` 或 `compose exec`。
3. **同源反代**：nginx 把 `/api` 转给 `api:8000`，前端与 API 同一个 Origin。
   于是 prod 不需要 CORS（`allowed_origins` 返回空列表就是这个前提），Cookie 也不用 `SameSite=None`。
4. **`Host` 必须用 `$http_host`**（带端口的原始 Host），不能用 `$host`：
   后端的 CSRF 同源校验拿 Host 拼出 `http://ip:port` 与浏览器的 `Origin` 比，少了端口就对不上，
   所有写请求 403「请求来源不被允许」——浏览器里表现为"点登录没反应"。
5. **`index.html` 必须 `no-cache`**：里面写着本次构建的哈希文件名，缓存住就会去请求上一版
   已删除的 chunk（页面空白、控制台一堆 404）。带哈希的 `/assets/` 反过来长缓存 30 天。
6. **演示机跑 http 的开关**：prod 模式默认给 Cookie 加 `__Host-` 前缀与 `Secure`，
   浏览器在 http 下会直接拒收——表现为"登录成功但立刻又变未登录"。
   新增 `EAW_INSECURE_HTTP=true` 时**同时**去掉前缀与 Secure（这两件事必须一起做），
   `.env.example` 里默认打开并写清"有 HTTPS 就改回 false"。
7. **镜像交付方式**：这台机器拉不到 Docker Hub（`unexpected media type text/html`），
   基础镜像走 `docker.m.daocloud.io` 打 tag，应用镜像在本地 `docker save` → `scp` → `docker load`。
   服务器上只 `docker compose up -d`，不 build（1.6 GB 内存上 `pnpm build` 有 OOM 风险）。
8. **不把种子挂启动**：`alembic upgrade head` 进 CMD，`reset_demo` 不进——
   种子会清库，挂在容器启动上等于"每次重启都清一次数据"。演示机要灌数据就手动跑，
   且脚本在 `EAW_APP_ENV=prod` 下默认拒绝，必须显式加 `--force`。

## D-024 · 期四 4D-3：依赖扫描的口径（修哪些、不修哪些）（2026-12-02）

扫描结果（2026-12-02）：

- 后端 `pip-audit`：1 个包 2 条 —— `pytest 8.4.2` 的 PYSEC-2026-1845，**已修**（→ 9.2.0）。
- 前端 `pnpm audit --prod`：9 条（2 high / 5 moderate / 2 low）→ **3 条 moderate**。

判定标准只有一条：**这个包到底跑不跑**，以及**触发条件我们满不满足**。

| 包 | 我们怎么用 | 结论 |
|---|---|---|
| `@vue/server-renderer <3.5.42` | SPA，**不跑 SSR**，代码里 0 处 import（是 vue 的传递依赖） | **修**（升 vue → 3.5.46，补丁级零 API 变化） |
| `vue-i18n <11.1.2` | 真在用（全站文案）；原型链污染要求消息对象来自不可信输入，我们是本地静态 JSON | **修**（→ 11.4.24，顺带修掉 2 low + 1 moderate） |
| `i18next <26.3.4` | **没装、0 处 import**（纯传递依赖） | **不修**：没被加载过，无暴露面；写进 README 的已知限制 |
| `echarts <6.1.0` | 5 处 import，图表页真用；XSS 要恶意 option + 攻击者可控数据，我们图表数据全来自自己库 | **不修**：跨 5→6 大版本，breaking 风险 > 收益 |
| `element-plus ≤2.11.0` | 全站 UI 骨架；`el-link` 的 href 我们传的都是站内常量 | **不修**：上游**没有补丁版本**（advisory 的 patched 是 `<0.0.0`），只能等或跳大版本 |

**扫描不接进 CI**：上游新 CVE 会让 CI 随机变红，和"这个提交有没有问题"无关。
做法是 `pip-audit` / `pnpm audit` 手动跑、结果写进 README 的"已知限制"，
并且**扫描命令本身记进 `AGENTS.md` §5**（含 `pnpm audit` 必须指定 npmjs 源这个坑）。

---

## D-025 · 期四补丁（phase4-1）开题：为什么单开一小期（2026-12-02）

期四已经收官并部署，这一段不是继续做期四的验收项，而是**对两个既有决定的显式反转**，
所以单独开 `docs/phases/phase4-1.md` 留档，决策从 D-025 起编号。

要反转的是这两条：

1. **4A 的决定**："`sys_config` 只放业务参数，密钥留 `.env`" +
   `RuntimeOut` 的注释"不做页面改 provider——那会让配置出现两个真相来源，而且密钥不该进库"。
   现在要做的恰恰是"页面上切 provider、页面上改密钥"。
   反转的理由：演示场景需要**现场切档**（面试时"我把向量档从 off 切到云端，问答立刻能答"
   比"我 ssh 上去改个文件"有说服力得多），而这个能力的成本可控（见 D-027 / D-029 的约束）。
   **不是**"当初想错了"——当初的约束（密钥不进库、单一真相）依然成立，只是这次用
   "页面覆盖 `.env` + 页面显示来源"和"密钥加密 + write-only"把代价显式付掉了。
2. **组织管理页**：`plan.md` 附录 A 本来就在范围内（"部门 · 员工 · 角色"），期二只做了
   表 + 接口 + 菜单码，页面一直排在队尾（`candidates.md` 里记着"排期排掉的，不是决定不做"）。
   这次补齐，与参照项目 `frontend/src/views/org/{dept,role,user}.vue` 对齐。

范围五块：配置落点（D-026）、档位可切（D-027）、旧向量处置（D-028）、密钥页（D-029）、组织管理（D-030）。

## D-026 · 配置落点：两份 `.env` 不拆，但要让变量真进容器

**之前**：讨论过把模型 key 拆到 `xxx/.env.ai`，与基础设施口令分离。
**现在**：不拆。每个运行侧一份：`backend/.env`（本地 dev，pydantic 的 `env_file`）、
`deploy/.env`（服务器，compose 的 `.env`），模型 key 与向量 key 都写在同一份里。

理由：拆开多两个文件、两处 `.gitignore` 规则、两处文档，收益（"发给别人排错时不带 key"）
在单人项目里很有限；而"谁在跑读谁目录下的文件"这条规则足够简单，不容易串。

**但有一个静默坑必须顺手修**：`deploy/docker-compose.yml` 的 api 只显式转发 4 个变量
（`EAW_EMBED_PROVIDER` / `EAW_RERANK_PROVIDER` / `EAW_LLM_BASE_URL|API_KEY|MODEL`），
`EAW_EMBED_BASE_URL` / `EAW_EMBED_API_KEY` / `EAW_EMBED_MODEL` / `EAW_RERANK_*` **根本没进容器，且不报错**。
填了 key 不生效、日志里也看不出来，是最难查的那种。
改成 api 服务加 `env_file: .env`（`EAW_DATABASE_URL` 仍由 `environment` 显式覆盖，因为要指向 `db`），
以后任何新变量自动进去，不用维护清单。

## D-027 · 检索档位可在页面切换：覆盖顺序、能力检测、缓存

**覆盖顺序（唯一解析点）**：`sys_config` 里的页面设置 → 没有则用 `.env` → 能力检测 → 降级。
页面必须显示"**当前生效：remote（来源：页面设置）**"，否则日后没人搞得清为什么改 `.env` 没反应。

新增三条业务参数（不是密钥，放 `sys_config` 名正言顺）：

| key | 值 | 含义 |
|---|---|---|
| `kb.embed_provider` | `local` / `remote` / `off` / 空 | 空 = 不覆盖 |
| `kb.rerank_provider` | 同上 | 同上 |
| `kb.provider_fallback` | `true` / `false` | 本地不可用时是否自动退云端 |

**能力检测不发外部请求**（页面一刷新就打一次付费接口不可接受）：

- `local`：`importlib.util.find_spec("sentence_transformers")` 与 `torch` 是否可导入；
  服务器容器里**没装**这套依赖（4D 为省 1.5 GB 镜像与内存砍的），所以恒为不可用——
  提示文案要说准："这台机器没装本地向量依赖"，而不是含糊的"内存不够"。
- `remote`：`base_url` 与 `api_key` 是否都非空；不校验连通性（那是按钮干的事）。

**降级**：选到 local 但不可用 → `fallback` 开则退 remote（若 remote 就绪）→ 否则 off，
并把"为什么降"写进返回值，页面照实显示。

**必须清缓存**：`get_embedder` / `get_reranker` 都带 `@lru_cache`，不清就会出现
"页面切了、要重启才生效"——这类问题最容易被当成"功能没做"（记进 `AGENTS.md` §5 #23）。

## D-028 · 切档后旧向量怎么办：指纹过滤 + 可重灌 + `vector_status` 第 4 档

**问题**：`kb_chunk.embedding_model` 存的是 provider + 模型 + 维度的指纹。换档后新查询的向量
和库里的旧向量**语义空间不同**，混在一起检索不会报错，只会让结果悄悄变差。

**处置**：检索时只取指纹与当前一致的块（旧块等于暂时不参与），并在页面显示
"有 N 篇文档的向量与当前档位不一致，已暂停参与检索"（N 由指纹比对算出来，是准确数）。

**为什么不自动重灌**：切一下档就打一串外部请求，容易失控。改成"提示 + 一键按钮"：

- 「全部重灌向量」+ `ElMessageBox` 二次确认（写清篇数、每篇耗时、期间检索不到）；
- 同步执行，**>20 篇提示分批**（现在 6 篇，几秒）；
- 单篇重灌是既有能力（页面上已有「重灌向量」），这次只补"全部"和确认框。

**`vector_status` 新增第 4 档 `3 = 未启用`**（CHECK 从 `IN (0,1,2)` 扩到 `IN (0,1,2,3)`，迁移 `0013`）：

- **切到 `off` 不把历史 `1 完成` 改成 3**：旧向量还在，切回同一模型可复用；
- `3` 只给"从未向量化过、且当前档位是 off"的文档；
- 旧行为（`off` 时把文档记成 `2 = 失败`、界面显示红色"失败"）是这次要修掉的误读源——
  明明只是"关了"，却长得像"坏了"。

## D-029 · 密钥可在页面维护：加密、write-only、连通性测试的三条限制

**形态照参照项目**（`frontend/src/views/system/ai.vue`）：接口地址 / 接口密钥 / 模型名称 + 保存 + 连通性测试；
密钥框"已配置，留空表示不修改"，出参一律掩码。差别有三处，都是我们比它多做的一步：

| 项 | 参照项目 | 我们 |
|---|---|---|
| 分组 | 只有一套端点（单模型出口） | 三组：对话 / 向量 / 精排，各自 `base_url` + `key` + `model` |
| 存储 | **明文入库**，只做出参掩码 | **加密入库**：`EAW_SECRET_KEY` 经 HKDF → Fernet |
| 连通性测试 | 只校验 `http(s)` 前缀，然后直接请求 | 三条限制，见下 |

**加密**：新增依赖 `cryptography`；`sys_config` 加一列 `is_secret`（同一条迁移 `0013`，**表数仍 38**）。
换 `EAW_SECRET_KEY` 后旧密文解不开——页面显示"需要重新填写"，这是明知的代价。

**write-only**：页面只回显 `sk-****abcd` 与"已配置 / 未配置"；密钥留空提交 = 保持原值；
审计只写"更新了 embed_api_key"，不写值。

**权限**：`system:config` + 超管（口径见 D-030：本项目把"超管"当技术人员）。

**连通性测试**：用填的 `base_url + key + model` 发一次最小请求（对话 1 token / 向量 1 段短文本 /
精排 2 条候选），页面写明"会调用一次真实接口"。三条限制：

1. 只允许 `http://` / `https://`（挡 `file://`、`gopher://`）；
2. 超时 5 秒、**不跟随重定向**；
3. 拒绝 `169.254.0.0/16`（云厂商元数据地址，唯一值得硬拦的目标）。

**不拦私网、不强制 https**：dev 演示要连本机 ollama / 内网 vLLM，拦了就没法演示；
而"能点这个按钮的人"已经是超管，风险等级够低。dev 与 prod 同一套规则，少一处分叉。

**`reset_demo` 保留 `is_secret=true` 的行**：否则每次灌种子 key 都没了，演示前要重填一遍。

## D-030 · 组织管理：三页对齐参照，仅超管，不加表不加码

**对齐**：参照项目有 `views/org/{dept,role,user}.vue` 三个页面；我们补 `views/Org/{Users,Depts,Roles}.vue`，
挂在「设置」下，复用已有 `system:dept` / `system:role` / `system:user` 三个码（**不加表、不加码**，表数仍 38）。
后端 14 个端点（`/org/depts` `/org/roles` `/org/users` 各增删改查 + 重置口令）本来就齐。

**权限口径**：只有超管。本项目把"超管"当**技术人员**（维护项目的人），
所以"改角色 = 能给自己勾上所有菜单 = 提权"这种事只该超管干。
实现上**接口层再加一道 `is_super`**，不依赖"菜单码恰好只有超管有"这种隐含条件。

**两个细节**：

- 重置口令由**管理员自己输入新口令**（带强度校验），不生成随机明文回显；
- 员工页的"是否合伙人"做成**只读标签**（数据来自 `partner_config`）。开关牵出分利比例与
  结算规则，属于合伙人模块的事，本期不碰（plan 附录 A 那句"合伙人身份开关并入员工页"留待那儿做）。

## D-031 · B 落地的三条实现口径（2026-12-02）

D-027 定的是设计，真写代码时有三处需要定得更细，记在这里免得下次又改回去。

**1. 解析结果连 `Settings` 一起返回，不新增 `get_embedder(kind=...)` 形参。**

`Effective.settings` 是 `conf.model_copy(update={"embed_provider": …, "rerank_provider": …})`，
调用方照旧 `get_embedder(conf)` / `get_reranker(conf)`。

- 之前考虑过给 `get_embedder` 加关键字参数，但那会让 10 处测试替身
  （`monkeypatch.setattr(..., lambda _conf: fake)`）全部要改写，收益为零；
- 顺带的好处：`_build_embedder` 的 `lru_cache` 天然按"生效档"分键，
  切档不会命中旧档的实例（清缓存仍然要做，见 D-027）。

**2. 降级时 `source=fallback`，用户选的值另给 `page_value`。**

一开始想用 `choice` 兼作回显（页面选的是 `local`，就显示 `local`），但降级时
`choice` 是"要的那一档"、`effective` 是"生效的那一档"，两者不等；而 `source` 说的是
**生效值的来源**，降级之后它确实不是页面设置。所以：

- `source` = `page` / `env` / `fallback`，页面显示"来源：页面设置 / 环境变量 / 自动降级"；
- `page_value` = `sys_config` 里的原始值（`None` = 页面没设、跟随 `.env`），下拉框回显只认它。

**3. 「自动回退」默认开。**

`kb.provider_fallback` 的种子值是 `true`。理由：这台机器能出结果比悄悄降级更重要，
而"降了"这件事在页面上是有字有据的（`ready_reason` 原文）。反过来若默认关，
服务器上选错 local 就变成一片"没有相关内容"，排查成本更高。

**另外顺手做了两件小事**：`sys_config` 的通用参数表里**隐藏**这三条键（`Configs.vue` 过滤），
它们只从「检索档位」卡片改——同一个值两个入口必然对不上；`vector_stats` 用
`fingerprint_for(kind, model)` 算期望指纹，不用为了统计去造一个 provider 实例。

## D-032 · C 落地：`3 = 未启用` 什么时候写、重灌被拒还是照跑（2026-12-02）

D-028 定了"加第 4 档 + 指纹过滤 + 可重灌"，真写的时候有四件事必须定死，否则状态机会自相矛盾。

**1. `3` 只给"一块向量都没有"的文档。**

`embed_document()` 发现当前档位是 `off` 时：

- 这块文档**从来没过向量** → 写 `3` + 原因（"未启用向量化：向量档是 off…"）；
- **已经有旧向量** → **什么都不改**，只记一条 info 日志。

后者是关键：把"完成"改成"未启用"会把"切回同一档就能复用"这条信息抹掉，
而这正是 D-028 说"切 off 不回改历史 1"的原因。同一个原则，入库与重灌两条路都要守。

**2. 档位是 `off` 时，「全部重灌」直接 400，不逐篇跑。**

逐篇跑的结果就是每篇都被写成"未启用"，用户看到"重灌完成"的提示却是 0 篇成功——比不做还糟。
所以 `reembed_all()` 先解析档位，`effective == off` 就 `BadRequestError`，把原因（含降级理由）原样回给页面。

**3. 重灌开跑前先把状态置 `0`。**

`embed_document()` 在调模型之前写 `vector_status = 0`。好处有两个：页面状态列能立刻变成「待向量化」
（也就是"重灌中"的可读化），进程中途被杀也留得下"这篇没算完"的痕迹——而不是一直显示"已入库"却其实没算。

**4. 一次最多 50 篇。**

同步接口，几十篇 × 每篇几秒会把网关超时读成"功能坏了"。超了报人话让分批；
前端的确认框在 >20 篇时就提示"建议分批"（两个数字不一样是有意的：20 是建议，50 是硬上限）。

**5. 迁移 `0013` 一条里同时建 `sys_config.is_secret`。**

D-029 原本就写的是"迁移 0013 同一条"。这一列 D 才开始用，但列先建好可以少一次迁移、
少一次 down/up 演练。⚠️ 迁移里改 CHECK 约束的名字必须过 `op.f()`，否则命名约定会**再加一次前缀**
（`ck_kb_document_ck_kb_document_vector_status_valid`，`upgrade` 当场炸）——已记 `AGENTS.md` §5 #26。

## D-033 · D 落地：密钥页的四条实现口径（2026-12-02）

**1. 页面上的三组值覆盖 `.env`，并且要在"能力检测之前"套上去。**

`providers.resolve()` 现在第一步就是 `ai_config.read_all()` + `apply()`，再做档位与能力检测。
顺序反了就会出现最难查的那种状态：**页面明明填了 key，却告诉你 remote 不可用**。
对话模型同理——`ai/gateway.py` 自己开一个短会话读页面值（读完就关，HTTP 请求仍在事务外）。

**2. 通用参数表**服务端**就排除** `is_secret` 行，`PUT /settings/configs` 也拒绝写密钥键。**

第一版没排除，结果「参数配置」表格里出现了一行 `gAAAAABrDucy…` 的密文——
那是一个**可编辑的输入框**，手一改就再也解不开了。这类东西不该出现在通用表格里，
只在「模型接入」有掩码回显。写入口也堵上：通用接口不知道要加密。

**3. 保存是"整批全有或全无"，但要说明是哪一组错了。**

`PUT /settings/ai-secrets` 一次收三组。任一组端点非法（比如 `169.254.169.254`）就整批 400，
错误信息带上组名（"对话模型端点不能指向链路本地地址…"）。没有做"逐组独立保存"：
三组共用一张卡片、一个保存按钮，逐组保存反而是三个按钮、三次点击。

**4. `reset_demo` 先快照再清库再写回。**

`TRUNCATE` 会连 `sys_config` 一起清。密钥行是用户手填的，重灌演示数据不该让人再填一遍：
先 `SELECT ... WHERE is_secret`，清完按原值 `INSERT` 回去（id 会变，没有别处引用它）。
实测输出：`保留 1 条密钥配置（is_secret=true，重灌不需要重新填 key）`。

## D-034 · E 落地：组织管理三页的口径（2026-12-02）

后端 14 个端点早就有了，E 只补页面与一道准入。四处需要说清楚：

**1. 写操作全部要超管，读仍然只认菜单码。**

`POST/PUT/DELETE /org/{depts,roles,users}` 与 `reset-password` 第一行就是 `require_super()`。
只靠菜单码不行：能改部门 = 能把自己挪进能看全公司数据的部门，能改角色 = 能给自己勾满菜单，
能改员工 = 能给自己换角色。读（列表/详情）不动——普通主管看自己部门的人是正常需求，
把它也拦掉等于把页面废了。

**2. `is_builtin` 是"种子自带"，不是"超管角色"。**

四个种子角色 `admin/purchase/sales/warehouse` 全是 `is_builtin=true`。第一版按 builtin 锁菜单码，
结果采购/销售/仓管三个角色**全都改不了**（真机上点到那个勾选框才发现是禁用状态）。
改成只锁 `code='admin'`：那是超管自己持有的角色，改它的菜单码可能把所有人锁在外面。

**3. 新增一个只读接口 `GET /org/menus`（本期唯一的新增接口）。**

角色页要勾 30 个菜单码。不在前端硬编码这份清单：加码时要改两处，漏一处页面就显示原始码。
现在由后端返回 `[{code, label}]`，标签放在 `app/core/menus.py` 的 `MENU_LABELS`——
和 `ALL_MENU_CODES` 同一个文件，加码时看得见。
⚠️ 这是范围级的"新增接口"，已在本轮报告里明确告知用户；不加表、不加菜单码。

**4. 员工页的两个只读字段。**

- 「是否合伙人」是**只读标签**：数据在 `partner_config` 里，开关牵出分利比例与结算规则，
  属于合伙人模块（D-030 早就这么定了），这里只显示；
- 「数据范围」列是**继承角色的**，一个员工挂多个角色时取**最宽**的那个（与
  `compute_principal()` 的口径一致：只放大不缩小）。

## D-035 · 上线（服务器同步）的三条口径（2026-12-02）

**1. 源码用 `git archive` 传，不用再 `scp -r` 整棵树。**

`~/eaw` 不是 git 仓库，之前是整棵树 scp 上去的。这次改成
`git archive --format=tar.gz --prefix=eaw/ HEAD` → scp 一个 5.4 MB 的包 → 在 `~/` 就地解开：
包里就是 `HEAD` 的确切内容，天然不带 `node_modules` / `.venv` / `.scratch`；
`deploy/.env` 不在 Git 里，**解开也不会覆盖服务器上那份**（解开后回查 13 个键仍在）。
保留"传源码"这一步不是为了跑服务（服务跑的是镜像），是为了 `docker compose exec api python scripts/…`
和下一次改 compose 时服务器上那份文件是对的。

**2. 要重建的是**两个**镜像。**

期四补丁同时改了后端（B/C/D 的接口与 `0013`）与前端（B 的设置页、C 的文档页、E 的三个组织管理页），
所以 `eaw-api` 与 `eaw-web` 都得重建。原计划只写"重建 api 镜像"是漏的——只看后端提交就会漏掉
`eaw-web`，上线后页面还是旧的、而且**不报错**（同 §5 #20 的"index.html 缓存"那一类）。
服务器上不 build（1.6 GB 内存上 `pnpm build` 有 OOM 风险，见 D-023.7）：本地 `docker save` → scp →
`docker load` → `docker compose up -d`。

**3. 服务器那 6 篇 `vector_status=2` 重灌成 `3`，统计行补上「未启用」。**

那 6 篇是补丁前入库的（当时没有第 4 档），记录的是"失败"，但真实原因是**向量档是 off**，
页面上六行红字「向量化失败」看着像出了故障。在容器里跑一遍 `scripts/kb_reseed.py`
（`off` 档不调模型，几秒）：6 篇全部 `3 未启用`，原因文本变成「未启用向量化：向量档是 off」。
**这是数据状态对齐，不是改判定规则**——`3` 的定义本来就是"入库时就没启用"，只是这 6 篇入库时还没有这一档。

顺带修一个只有服务器上才看得见的显示问题：档位卡片里「向量统计」原来只列
已向量化 / 过期 / 失败 / 待处理，`off` 档下四个数全是 0，读起来像"6 篇什么状态都不是"。
补上 `· 未启用 N`（`unavailable > 0` 才显示）。dev 库里 `done=6`，这个空档在本地一直没露头——
又是一次"编译过 / 本地跑过不等于看过真页面"（`AGENTS.md` §6 #5）。

## D-036 · 模型接入：只继承 key、换成在售的模型名（2026-12-02）

**触发**：用户填 key 时提了两件事——① 向量与精排是同一串百炼 key，"没必要分两个"；
② 要用的模型是 `qwen3.7-text-embedding-flash` / `qwen3.7-text-rerank`。两条都核过官方文档才动手。

### D-036.1 只继承 `api_key`，不继承端点与模型名

`ai_config.inherit_rerank_key()`：精排 key 留空时用向量那组的。

- **为什么只借 key**：端点是两条不同的路径（向量 `.../compatible-mode/v1` + 代码拼 `/embeddings`；
  精排是完整的 `.../services/rerank/text-rerank/text-rerank`），模型名一个向量一个精排，
  永远不可能相同。整组"借"过来只会借错。
- **显式填了就以精排自己的为准**：继承是兜底，不是覆盖（`test_explicit_rerank_key_wins_over_embed_key`）。
- **两组都没有时不许"借"出一个空串冒充就绪**（`test_both_keys_missing_still_reports_not_ready`）。
- **连通性测试同一口径**（`read_group_with_inherit()`）：否则页面会出现
  "向量那组明明能用、点精排的测试却说我还没填密钥"这种自相矛盾。

### D-036.2 三个模型名一起换掉

| 组 | 之前 | 现在 | 依据 |
|---|---|---|---|
| 对话 | `deepseek-chat` | **`deepseek-flash`** | 实测 `GET /models` 只回 `deepseek-flash` 与 `deepseek-v4-pro`；`deepseek-chat` / `deepseek-reasoner` 是弃用别名（官方标注 2026-07-24 移除） |
| 向量 | `text-embedding-v3` | **`qwen3.7-text-embedding-flash`** | 默认 1024 维，与 `kb_chunk.embedding = vector(1024)` 一致 → **不用写迁移、不用换维度** |
| 精排 | `gte-rerank-v2` | **`qwen3.7-text-rerank`** | ⚠️ `gte-rerank-v2` **已于 2026-05-30 下线**，线上继续用它直接报错 |

### D-036.3 顺手修的两个形状问题（不修就会 400）

1. **精排不再发 `return_documents`**：百炼文档写明这个参数只对 `gte-rerank-v2` / `qwen3-rerank` /
   `qwen3-vl-rerank` 有效，`qwen3.7-text-rerank` **不支持**。我们只要分数，本来也不需要原文回传；
   连通性测试的探针 payload 同步改掉。
2. **`EAW_EMBED_BATCH_SIZE` 默认 16 → 10**：百炼同步 `/embeddings` 一次最多 **10 条**文本，
   超了直接 400。入库按这个值分批（`services/kb.py`），所以它不只是"性能参数"。

### D-036.4 DeepSeek 默认带「思考」，不算 bug 但要知道

`deepseek-flash` 默认开思考模式。同一句提问实测：

| 设置 | 耗时 | completion tokens | 其中 reasoning |
|---|---|---|---|
| `max_tokens=800`（现状） | 1865 ms | 148 | 102 |
| `max_tokens=800` + `reasoning_effort=none` | 970 ms | 63 | 0 |

`EAW_LLM_MAX_TOKENS` 默认 800 够用（正常回答 150 上下），所以**这次不改代码**；
但"回答很短却要 1.8 秒"是这个原因，别当成网络慢。真要快，将来给网关加
`reasoning_effort` 透传即可（属于新开关，不在本期）。

### D-036.5 用例不再读开发者 `.env`；测试 353 → 356

填上真 key 之后本地 `pytest` 一次红 6 条，把档位改成 `remote` 又红 1 条——**用例在悄悄依赖
开发者本机的 `.env`**，而 CI 没有这个文件。修法在 `tests/conftest.py` 加 autouse 夹具
`_no_real_model_endpoints`，把三组的端点 / 密钥 / 档位 / 模型都压回 `Settings` 的默认值
（= CI 的样子）。以后新增"会读 `.env` 的配置项"，同步往 `_AI_ENV_DEFAULTS` 加一行。
根因写进 `AGENTS.md` §6 #11。

新增 3 条用例（继承 key 的两条 + 都没 key 时不许冒充就绪），全库 **353 → 356**。

## D-037 · 本地模型名与云端模型名拆成两个字段（2026-12-02）

**触发**：`remote` 档真跑通后把向量档切到 `local`，页面显示 `local:qwen3.7-text-embedding-flash`——
实际加载的是 `EAW_EMBED_LOCAL_PATH` 里的 bge-m3。用户当场指出"这个误导问题得修，肯定不能这样显示"。
（这件事是 D-036 落地后才显形的：以前 `.env` 里只有一个名字，切档也不会变。）

**之前**：一个 `EAW_EMBED_MODEL` 同时服务两档（`rerank_model` 同理）。切档只换 provider，模型名不变，
于是**显示的名字与实际加载的权重不是一回事**。指纹本身是稳定的（过滤没出错），
但页面在骗人——这比功能坏了更糟，因为看到的人会以为自己在看 bge-m3 的结果。

**现在**：

| 字段 | 谁用 |
|---|---|
| `EAW_EMBED_MODEL`（默认 `bge-m3`） | **local 档**，本地权重的名字 |
| `EAW_EMBED_REMOTE_MODEL`（可空） | **remote 档**；留空则沿用 `EAW_EMBED_MODEL`（老配置不炸） |
| `EAW_RERANK_MODEL` / `EAW_RERANK_REMOTE_MODEL` | 同上 |

- 取值只有一处：`embedding.model_for()` / `rerank.model_for()`；`get_embedder`、`get_reranker`、
  `Slot.model`、`/settings/runtime` 的 `embed_model` / `rerank_model` 全走它。
- **页面「模型接入」填的模型名写进 `_REMOTE_MODEL`**：那张表本来就是云端接入（base_url + key + model
  三件套），写进本地字段正是这个 bug 的来源。表头也改成「模型名（云端）」。
- 指纹随之变成 `local:bge-m3` / `remote:qwen3.7-text-embedding-flash`，两个名字各自算数；
  切档后旧向量照样"过期"、要重灌——这条口径（D-028）没变。

**代价**：`.env` 多两行；不知道 `_REMOTE_MODEL` 的人会以为"我改了 EAW_EMBED_MODEL 怎么没用"，
所以两份 `.env.example` 与 `.env` 里都写了"云端写 `_REMOTE_MODEL`，本地写 `MODEL`"。

**测试 356 → 358**：新增「档位的模型名跟随生效 provider」与「没配 `_REMOTE_MODEL` 时回退到本地名」
两条；另修 `test_provider_page_values_reach_the_resolver`——它原来断言页面模型进 `embed_model`，
现在页面模型进的是 `_REMOTE_MODEL`，而 runtime 的 `embed_model` 返回**生效档**的模型名。

## D-038 · 组织管理从「设置」挪成顶级分组（2026-12-02）

**触发**：用户看完侧栏截图后指出——"设置里应该是关于这个系统的一些配置项，人员/部门/角色属于业务层，
应该在左侧单开一个「组织管理」"。**这是对的**，E 当时放 `/settings/org/*` 只是图省一个顶级菜单。

**之前**（D-034 落地时）：三条路由挂在 `/settings/org/users|depts|roles`，
「设置」下挤了五项：参数配置 / 操作日志 / 员工管理 / 部门管理 / 角色管理。

**现在**：

| 分组 | 路径 | 菜单码 |
|---|---|---|
| **组织管理**（顶级，排在「设置」之前） | `/org/users` · `/org/depts` · `/org/roles` | `system:user` · `system:dept` · `system:role` |
| 设置 | `/settings/configs` · `/settings/logs` | `system:config` · `system:log` |

**为什么这个改动值得做**：设置回答的是"这个系统怎么跑"（模型、阈值、审计）；组织回答的是
"这家企业里有哪些人、各能干什么"。混在一个菜单里，日后"给部门加个负责人"就会和"调个阈值"
挤在同一处。顺带把最后一个不一致也消掉了——**接口前缀本来就叫 `/api/v1/org/*`**，
只有前端菜单挂在 `/settings/org` 下。

**没跟着改的两处**（写清楚，免得下次当成漏的）：

1. **菜单码不改名**：仍是 `system:user|dept|role`。改成 `org:*` 要迁移 `sys_role.menu_codes` 里
   存的 JSON（4 个内置角色 + 服务器库各一次），而页面显示的是 `MENU_LABELS` 里的中文名，
   用户根本看不到码——收益只是"看起来整齐"，代价是一次迁移加一次上线，不值。
2. **页面与接口都不动**：32 个路由页、30 个菜单码、`/org/*` 那 14 个端点一个没改，
   只是把三条路由从 `/settings` 挪到 `/org` 顶级分组。

**验证**：`admin` 侧栏出现「组织管理」（员工 / 部门 / 角色三页），「设置」只剩两项；
`buyer01`（没有这三个码）依旧看不到「组织管理」。截图 `docs/evidence/phase4-1/h-org-top-level-menu.png`。

## D-039 · 「模型接入」的回显补上 `.env` 那半（2026-12-02）

**触发**：讨论"期四补丁还留了什么"时用户问"模型配置那部分是不是假的、只是个前端按钮"。
查下来方向正好相反：**写入是真的**（页面值加密入库、优先级高于 `.env`），**只有回显是错的**——
`GET /settings/ai-secrets` 只读库里那九行 `ai.{kind}_{base_url|api_key|model}`，`.env` 的值从这条接口里
出不来。于是 `.env` 配好、页面从没保存过时，表格三行都是空框 + 「未就绪」，而同屏档位卡写着
「云端生效」、向量统计挂着 `remote:qwen3.7-text-embedding-flash`。

三个连带哑点（同一根因）：

1. 每行的「测试」在 `.env` 模式下也点不动——`payload.base_url or stored.base_url` 里的 `stored` 取的是
   页面值，直接 400「还没填端点」。这张表**唯一的自检入口**在 `.env` 模式下是哑的；
2. `ready` 的定义是 `bool(base_url and api_key and model)`，**只看页面**；
3. D-036 的 key 继承只修了探针（`read_group_with_inherit`），表格仍读不继承的那份——精排明明能用却显示「未就绪」。

**为什么算缺陷而不是美观问题**：管理员看到「未就绪 + 空框」会照着填一遍，而**页面值写进库之后就压住 `.env`**。
一次错误显示被引导成一次真实的配置变更，此后改 `.env` 不再生效。

**现在**（只动读，不动写）：

| 层 | 改动 |
|---|---|
| `services/ai_config.py` | 新增 `GroupView` + `read_views()`：一次 `read_all` 后在内存里算三组，**同时留下页面值（`page`）与 `.env` 值（`env_*`）**，并给出生效的 `base_url` / `model` / `key_from` / `source` / `ready`。新增 `read_effective_group()` 取代 `read_group_with_inherit()`：与 `providers.resolve()` 同一个顺序（`apply()` → `inherit_rerank_key()`），探针因此也能落到 `.env` |
| `schemas/settings.py` | `AiGroupOut` 补 `env_base_url` / `env_model` / `env_key_set` / `key_from` / `source`；`ready` 的语义改成"按生效那份算" |
| `api/v1/settings.py` | `_ai_payload` 走 `read_views()`；探针的兜底值走 `read_effective_group()` |
| `Configs.vue` | 行首多一个来源 tag（`页面` / `.env` / `页面+.env` / `未配置`）；端点与模型名空着时占位符写「跟随 .env：xxx」；密钥占位符按 `key_from` 分五种（`.env 已配置` / 沿用页面向量组 / 沿用 `.env` 向量组 / 掩码 / 未配置） |

**没动的**（这条线是红线，D-029）：提交语义一个字没改——留空仍"不动这一项"；`.env` 的密钥明文仍然不出接口，
只回布尔 `env_key_set`；审计仍只记掩码。

**顺手补的**：`tests/conftest.py` 的 `_AI_ENV_DEFAULTS` 补上 `EAW_EMBED_REMOTE_MODEL` / `EAW_RERANK_REMOTE_MODEL`
——D-037 新增的两个配置项当时漏了，正好是 §6 #11 说的"新增会读 `.env` 的配置项要同步加一行"。

**测试 358 → 363**（+5）：`.env` 配好即就绪且不回明文 / 页面值与 `.env` 混用时页面优先（`source=page+env`）/
精排沿用页面向量组的 key（`key_from=embed_page`）/ 探针落到 `.env`（不再 400）/ 两处都没配时诚实说"未配置"。

**验证**（dev，`docs/evidence/phase4-1/i-ai-connect-env.png`）：三行全部「已就绪 · .env」，占位符分别是
`https://api.deepseek.com`、`…/compatible-mode/v1`、完整 rerank 端点；密钥行「已配置（.env），留空不改」，
精排「留空 = 沿用 .env 向量那组的 key」。三个「测试」全通：对话 852 ms、向量 268 ms、精排 279 ms。

**一条口径**：`source` 只看**端点与密钥**，不看模型名——`Settings` 里模型名有默认值（`gpt-4o-mini` / `bge-m3`），
拿它当"`.env` 配过了"会给一行什么都没配的表标上「来源：.env」。

## D-040 · 试用反馈修正：演示账号资料 / 头像 / 口令（2026-12-17）

**触发**：用户在已部署的演示站上试用，发来截图——个人中心四个账号显示的是同一份资料（`admin`、
`18888888888`、`502431556@qq.com`、「超级管理员」）；点「保存」提示成功但刷新就没了；头像换不了；
锁屏弹窗里写着「Archer」。同期发现 `sales01` 进「合伙人」、`wh01` 进「库存 → 收货」会弹
「缺少功能权限：…」。

**范围（用户定）**：这一轮只改**演示数据与个人中心回显**；两处权限 403 和「保存 / 改密 / 头像上传」
这类还没接的写入口，先只分析、不改，记进 `docs/candidates.md`。新开 `docs/phases/phase6.md` 记录。

### D-040.1 演示口令改为 `testtest`

- `app/seed/__init__.py` 的 `DEMO_PASSWORD` 由 `Eaw@2026demo` 改为 `testtest`；
- 同步改：登录页的「演示账号（口令 …）」与四个快速填充按钮、`deploy/smoke.sh` / `deploy/bench.sh` 的登录、
  `frontend/e2e/purchase-chain.spec.ts`、`tests/test_org_scope.py` 与 `tests/test_purchase_chain.py` 里写死的旧口令；
- **口令规则（回答用户的问题）**：没有复杂度要求——不查大小写、数字、符号、也不查字典。
  两条硬限制：**至少 8 个字符**、**最多 72 字节**（bcrypt 上限，中文一字 3 字节）；自己改密时新旧口令不能相同。
  `testtest` 正好 8 个字符，合法。实现见 `app/core/security.py`（`MIN_PASSWORD_LEN` / `MAX_PASSWORD_BYTES`）
  与 `app/schemas/auth.py`（`min_length=8, max_length=72`）。

### D-040.2 四个账号的手机号 / 邮箱

种子的 `_ensure_user()` 增加 `phone` / `email` 两个入参（原来没传，库里四个账号都是 NULL），各给一份测试数据：

| 账号 | 手机号 | 邮箱 |
|---|---|---|
| admin | 13800000001 | admin@example.com |
| buyer01 | 13800000002 | buyer01@example.com |
| sales01 | 13800000003 | sales01@example.com |
| wh01 | 13800000004 | wh01@example.com |

### D-040.3 头像：一张纯黑 PNG

- 新建 `frontend/src/assets/imgs/avatar-solid.png`（256×256，纯黑），顶栏 / 个人中心 / 锁屏页 / 锁屏弹窗
  四处从 `avatar.jpg` 换成它，旧文件删除。四个账号统一这一张。
- **没有**做"按用户存头像"：`sys_user` 没有头像字段，也没有上传接口（`saveAvatar` 原来只 `console.log(base64)`）。
  头像弹窗里的「保存」改成如实提示「头像修改还没接入」，不再假装成功。

### D-040.4 个人中心回显改成真数据（只读）

- `/auth/login` 与 `/auth/me` 的 `UserProfile` 增加 `phone`、`email`、`role_names`；
  `api/v1/auth.py` 加 `_user_profile()`，按 `role_ids` 现查角色名；
- `PersonalCenter.vue` 原来 `fetchDetailUserApi` 里写死了一份 admin 资料（id=1、18888888888、
  502431556@qq.com、超级管理员）→ 改成读 `userStore.getUserInfo`（登录与 `/auth/me` 下发的那份）；
- 右栏「基本信息」表单的初值也映射成真实值（`real_name` / `phone` / `email`）；
- **没改**：`EditInfo.vue` / `EditPassword.vue` 的「保存」仍是占位（只弹成功、不调接口）。
  后端其实早有 `POST /auth/change-password`，前端也导出过 `changePasswordApi` 没接；
- 测试：`test_me_after_login` 补 `phone / email / role_names` 三条断言（条数不变，仍 363）。

### D-040.5 两条权限 403：只分析，未改

`wh01` 收货页与 `sales01` 合伙人页两处是既有缺陷，分析写进 `phase6.md` 与 `candidates.md`，本轮不动代码。
服务器也没重上：线上仍是旧资料、旧口令、旧头像。

## D-041 · 期六续：两条权限提示的处置决定（2026-12-17）

D-040.5 里只分析未改的两条，用户 2026-12-17 给出了处置。

### D-041.1 sales01 合伙人页：只改前端（选「改法 1」）

- `Partner/Index.vue` 的 `loadUsers()` 前加 `hasMenu('system:user')` 守卫：没有就不发 `GET /org/users`；
  `users=[]`、`canPickUser=false`，页面退回“登记业绩只能给自己”（原有逻辑已经在）。
- **改法 2**（新增一个只回 `id + 姓名` 的候选人接口）**不做**，已记 `candidates.md` 并标「非必要」。
- 不给销售 `system:user`。

### D-041.2 wh01 收货页：三层全同意

1. 前端守卫：`loadLookups()` 没有 `md:supplier` 就不请求；lookup 失败不打断主列表；
2. 供应商名由申请 / 收货接口带 `supplier_name`（或只回名字的只读接口），不要给仓管供应商主数据权限；
3. 以 `inv:stock` 为准的待收货入口 + `inv:stock` 的收货动作跳过「本部门」数据范围
   （`post_receipt` → `get_request` → `ensure_visible` 现在会 404，要动后端口径）。

### D-041.3 状态

**决定已定，代码还没写**。用户准备手动 compact，之后再继续。
当前工作区有**未提交**的文档改动（phase6 / candidates / STATUS / 本文 D-041）。用户明确要求：
本地 demo 没做完之前不要 commit / push / 跑 CI。

## D-042 · 期六续：wh01 收货链打通（2026-12-17）

**触发**：D-041 用户确认的三层。`wh01` 只有 `inv:stock`（没有 `purchase:request` / `md:supplier`），
数据范围是仓储部；原页面的待收货与申请详情都借用采购申请接口，既被菜单码挡，又被本部门范围挡住。
这次以「收货是仓库的动作」为准，对齐 `so:ship` 的跨部门出库口径。

### D-042.1 前端

- `Partner/Index.vue`：`loadUsers()` 先判 `userStore.hasMenu('system:user')`；没有就不发
  `GET /org/users`，`users=[]` / `canPickUser=false`，登记业绩退回「我自己」。
- `Inventory/Receipts.vue`：
  - lookups 改为先判 `md:item` / `md:supplier` 再请求，单条失败不打断主列表
    （`Promise.allSettled`）；`wh01` 不再因为 `md:supplier` 403 把整页拖空。
  - 待收货改调新入口 `GET /purchase/receipts/pending`（`inv:stock`，全企业）；行里自带 `items`，
    「整单收货」确认框不再为拿明细去调 `purchase:request` 的 `/requests/{id}`。
  - 供应商名改读接口的 `supplier_name`，不再依赖供应商主数据下拉。

### D-042.2 后端（动权限口径）

- `RequestOut` / `ReceiptOut` 增 `supplier_name`（只读派生字段，不改表）；
  申请列表 / 详情 / 动作返回与收货单列表 / 详情 / 收货 / 撤销返回都带。
- 新增 `GET /purchase/receipts/pending`（`require_menu(Menu.STOCK)`）：
  `approval_status='approved' AND receipt_status != 'full'`，**不套数据范围**，
  按 id 倒序分页，并带明细 `items`；准入只认 `inv:stock`，不借 `purchase:request`。
- `post_receipt` 与 `reverse_receipt` 取申请时用 `get_request(..., check_scope=False)`：
  `inv:stock` 的收货 / 撤销动作跨部门，和 `so:ship` 的 `ship_order(check_scope=False)` 同口径。
  申请 CRUD / 审批仍走原来的 `purchase:request` + 数据范围，不放大。
- 没有新增表 / 迁移；没有给 `wh01` 加 `purchase:request` / `md:supplier`，没有给 `sales01` 加 `system:user`。

### D-042.3 状态

已实施（本地 dev）。验证与截图见 `docs/phases/phase6.md`；未 commit / push / 跑 CI。

### D-042.4 收尾：提交、CI 与上线（2026-12-17）

- 用户 01:12 验收本地 demo，同意 commit / push / CI / 上线；README 明确不用改。
- 提交 `45092a3`（`fix: 期六续——合伙人页与仓管收货链的 403 修复`）已推 `origin` + `gitee`。
- CI [run 49856574401](https://github.com/ColdZeda/enterprise-ai-workbench/actions/runs/49856574401) 双 job 绿：
  frontend 01:14:57→01:16:00（63 秒）；backend 01:14:58→01:20:44（5 分 46 秒）。
- 上线：本地 `docker compose build api web`（api 457 MB / web 77.9 MB）→ `docker save` → gzip（128 MB）→ scp →
  服务器 `docker load`；服务器 `~/eaw` 用 `45092a3` 的 `git archive` 替换（`deploy/.env` 保留），
  `docker compose up -d --remove-orphans --force-recreate api web`。三容器 healthy；`alembic current = 0013`
  （本轮无新迁移）；部署前 `pg_dump` 备份 `/root/eaw-before-phase6.sql`（747K）。
- **服务器演示数据向 D-040 对齐**：部署前 `sys_user.phone/email` 全是 NULL、口令还是旧的；上线后在 api 容器跑
  `python scripts/reset_demo.py --yes --force`（清 38 张表 / 5 序列，保留 1 条 `is_secret` 配置）+
  `python scripts/kb_reseed.py`（6 篇 / 42 块 / `vector_status=1`）。`deploy/smoke.sh` 五项全过。
- 线上验证：旧口令 401，`testtest` 登录 200 且 `/auth/me` 有手机 / 邮箱 / `role_names`；buyer01 建并审批
  `PR-20261217-0003`，wh01（`inv:stock`、仓储部）待收货可见（带 `supplier_name` / `items`）→ 收货
  `RC-20261217-0003` → 撤销成功 → 待收货回 1；公网 Playwright：`sales01` 合伙人页只调
  `/partner/performances`、无 `/org/users` / 403；`wh01` 收货页只调 pending + `md/items`、无 `/md/suppliers` /
  `/purchase/requests` / 403。服务器同样留一张已批准未收货的 `PR-20261217-0003` 给 wh01 演示。
- 2026-12-17 期六封口；README 未改。

### D-042.5 封口后文档补丁：README 补齐演示账号（2026-12-17 下午）

- 用户 2026-12-17 下午说 README 的演示账号 / 口令等信息要补。此前的「README 未改」是当时按用户要求，
  本次按用户后补要求更新；只改文档，不改代码、不再动服务器。
- 核对：旧口令 `Eaw@2026demo` 在 `70c03d2` 已经从 README 正文去掉，本地 / GitHub / Gitee 三份文本一致；
  旧口令现在只留在 plan-changes / phase6 / phase1 的改动历史里。这次补的是说明：
  - 顶部在线演示改为四个账号 `admin` / `buyer01` / `sales01` / `wh01`，口令均为 `testtest`；
  - 「跑起来」后新增演示账号表（账号 / 角色 / 手机号 / 邮箱），并注明登录页一键填充；
  - 「实测与规模」的测试数 363 → 365。
- 只改 `README.md`；docs-only 提交带 `[skip ci]`，推 `origin` + `gitee`。







---
