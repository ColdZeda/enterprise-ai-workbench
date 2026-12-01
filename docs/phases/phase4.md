# phase4 — 补齐与交付

> 对应 `docs/plan.md` §7「期四」。阶段结束封口。
> 起点：32 张业务表 / 25 个菜单码 / 258 个测试；剩 7 张表 + 若干页面（见 `STATUS.md`）。

## 目标

补齐参照项目有、我们还没做的部分，并把工程加固到"能在真实环境跑"。

**分四段做，每段独立验收、独立提交**（一次做 7 张表 + 6 个页面会让验收变成"看起来都做了"，
前三次翻车都出在这里：`phase3.md` 的门槛从 11-29 挂到 12-01 没人碰）。

| 段 | 名字 | 表 | 页面 | 菜单码 |
|---|---|---|---|---|
| **4A** | 基础配置与审计 | `sys_config`、`sys_oper_log` | 设置（参数配置 / 模型与环境 / 操作日志） | `system:config`、`system:log` |
| **4B** | 智能体搭建 | `agent_config`、`agent_exec_record` | 智能体搭建 3 子页（简易 / 高级 / 执行记录） | `agent:build`、`agent:record` |
| **4C** | 库存与知识库补口 | `inv_stock_warn`、`kb_chat_history`（**`kb_doc_version` 决定不做**，见 D-020.1） | 库存预警页、知识库问答历史抽屉、消息中心整页、批量导入导出最小版 | `inv:warn`、`notice:center`、`md:import` |
| **4D** | 加固与交付 | — | — | — |

排序理由：4A 的 `sys_oper_log` 是后面三段"有没有真的跑到"的证据来源（谁在什么时候点了什么），
先有它，4B/4C 的验收不必再靠手工记；`sys_config` 是 4B 智能体参数的落点。

---

## 4A · 基础配置与审计

### 表

- [x] `sys_config`：`config_key` + `config_value` + `value_type` + `group_code` + `name` + `remark`
      + `updated_by` + 时间戳；**`UNIQUE(enterprise_id, config_key)`** —— 迁移 `0010`
- [x] `sys_oper_log`：`trace_id` / `user_id` / `username` / `module` / `action` / `method` / `path`
      / `target_type` / `target_id` / `detail` / `ip` / `status_code` / `duration_ms` / 时间戳
      + 三个索引（企业+时间、user+时间、module+action）

### 红线（写进代码注释，不靠自觉）

- **敏感配置不进库**：`secret_key`、数据库口令、模型 API key 一律留在 `.env`。
  `sys_config` 只放**业务可调参数**（审批金额门槛、库存预警阈值、KB 拒答阈值下限、列表默认页大小）。
  理由：能读 DB 的人就能读全部配置，等于把密钥铺开。
- **模型配置页只读回显**：`EAW_*_PROVIDER` / 模型名 / 阈值来源照 `.env` 显示，改要改 `.env` 并重启。
  不做"页面改 provider"——那会让 `settings` 出现两个真相来源。
- **操作日志不进业务事务**：中间件在**响应之后**用独立会话写，写失败只记 warning，不影响业务响应。
  `detail` 走日志脱敏函数 + 截断 2 KB；GET 不记（访问日志已有）。

### 接口

- [x] `GET /api/v1/settings/configs`（按 `group_code` 分组返回）、`PUT /api/v1/settings/configs`（批量改，带 `value_type` 校验）
- [x] `GET /api/v1/settings/oper-logs`（分页 + `module` / `action` / `user_id` / 时间段过滤）
- [x] `GET /api/v1/settings/runtime`（只读回显：环境、provider 三档、阈值、版本）
- [x] 另有 `GET /api/v1/settings/banner`（**无菜单码**：工作台横幅文案，见下）

### 页面

- [x] `/settings`：三 tab（参数配置可编辑表格、模型与环境只读卡片、操作日志列表 + 过滤）
      —— 实际做成**两个路由**：`/settings/configs`（参数配置 + 模型与环境卡片）、
      `/settings/logs`（操作日志），各一个菜单码，谁也别替谁开门
- [x] 参数改动后写一条 `sys_oper_log`（`module=settings`、`action=update_config`）

### 验收

- [x] 改一个参数 → 刷新后仍在 → 操作日志里出现一条，`detail` 里是"从 X 改成 Y"
- [x] 用 `sales01`（无 `system:config`）打开 `/settings` 看不到"参数配置"tab，直接调接口 403
- [x] `detail` 里粘口令 / cookie / token 时被脱敏（用例断言，不靠人眼）

### 4A 证据（2026-12-01）

| 项 | 实测 |
|---|---|
| 表数 | 32 → **34**；菜单码 25 → **27**（`system:config`、`system:log`）；测试 258 → **270** |
| 迁移 | `0010_sys_config_oper_log.py`；`upgrade head` 在 dev 库跑通 |
| 配置真生效 | 门槛改 5000 → 100，`GET /settings/configs` 与 `approval_threshold()` 都变；改回 5000 复原 |
| 横幅真生效 | `demo.banner` 填「演示环境：数据可随意改，AI 只出草稿」→ 工作台顶部出现绿条（截图 `settings-banner-workbench.png`） |
| 审计真落库 | 保存配置后 `sys_oper_log` 出现 `module=settings / action=update_config / 200 / 20ms`，`detail`＝「二级审批金额门槛（purchase.approval_threshold）5000 → 100；工作台横幅文案（demo.banner） → 演示环境：…」（截图 `settings-oper-log.png`） |
| 顺带验到 | `kb_reseed` 的 6 次上传也被自动记成 `module=kb / action=create`；登录记 `module=auth`，`user_id=0`（登录接口还没走到 `get_principal`，如实记"未认证"） |
| 失败路径 | `system.list_page_size` 填 `abc` → **400**，`detail` 为空（校验在 `set_detail` 之前就抛了）；库里两次尝试各留一行 `status_code=400` |
| **没截到的** | 400 的 Toast：`ElMessage` 3 秒消失，工具往返比它长（与 `D-017.5` 同一个坑）。消息文案由用例断言「必须是整数」，没假装截到图 |


---

## 4B · 智能体搭建

- [x] `agent_config`：简易 / 高级两形态合一表（`mode` = simple / advanced），高级只存**固定链**定义
      （**不做 DAG、不做节点表**，参照的节点表本身不执行）—— 迁移 `0011`
- [x] `agent_exec_record`：一次执行的完整记录（输入 / 步骤 / 输出 / 耗时 / 状态），与已有
      `agent_task`（任务定义）、`agent_exec_log`（单步日志）区分：**task 是"要做什么"，record 是"这次做得怎样"**
- [x] 3 子页：简易智能体（表单 + 试跑）、高级智能体（固定链选择 + 试跑）、执行记录（列表 + 抽屉看步骤）
- [x] 试跑走已有 Gateway + ToolPolicy，**不新增工具档位**（新增的只是一个场景 `agent_build`：
      白名单 = 4 个只读工具，草稿工具不进来）

**工具不是模型挑的，是人在页面上勾的**——这是 4B 与"AI 助手"最大的区别：
助手让模型在允许的工具里挑，搭建页把工具**写死在配置里**。模型只写最后那段话。

### 4B 证据（2026-12-01）

| 项 | 实测 |
|---|---|
| 表数 | 34 → **36**；菜单码 27 → **29**（`agent:build`、`agent:record`）；测试 270 → **285** |
| 迁移 | `0011_agent_config_record.py`；`upgrade head` 在 dev 库跑通；`_ALL_TABLES` 同步到 36 张 |
| 简易形态 | 种子「库存周报助手」勾 2 个工具 → 试跑 2 步（`query_stock` 8 个物料 / `query_pending_requests` 0 张待审批），11 ms，截图 `agent-simple-run.png` |
| 高级形态 | 种子「补货三查」固定链 3 步 → 试跑按序执行：`query_stock{below_safety:true}` 命中 **2 个低于安全线**（IT-002/IT-003）、`query_price_history{IT-002}` 1 条历史价、`query_supplier` 3 家，18 ms，截图 `agent-advanced-run.png` |
| 记录页 | 两次试跑都落库，列表显示形态 / 步骤数 / 状态 / provider / 耗时；进抽屉看每步参数与摘要，截图 `agent-records.png` |
| 无模型时的行为 | `provider=rule`、`fallback_reason=no_endpoint`，输出是**工具事实清单**（不编），页面标「降级」 |
| 失败路径 | ① 停用后试跑 → 400，**库里没有新记录**（在按钮上点了真实一轮，`agent_exec_record` 仍是 2 条）；② 用例 `test_step_without_permission_marks_record_failed`：只有 `agent:build` 没有 `inv:stock` 的账号跑第一步就失败，记录 `status=failed`、`steps[0].error` 含「权限」 |
| 权限分开 | `sales01` 三个接口（configs / records / tools）全 403；`agent:task` 也不给他——三个码各管各的 |
| **没截到的** | 400 / 校验错的 Toast（`ElMessage` 3 秒消失，同 D-017.5）。文案由后端用例与前端 `JSON.parse` 兜底断言，没假装截到 |


## 4C · 库存与知识库补口

### 4C-1（2026-12-01 完成）

- [x] `inv_stock_warn`：**预警台账，不是规则表**。规则只有一条：
      `md_item.safety_stock × sys_config.stock.warn_ratio`（4A 那条「预留」配置在这里接通）。
      扫描幂等、恢复自动收口、历史行不删；页面 `/inventory/warns`（菜单码 `inv:warn`）
- [x] `kb_chat_history`：问答历史（问题 / 答案 / 命中块定位 / 是否拒答 / 耗时），
      只给本人看；页面在知识库问答的「我的提问记录」抽屉
- [x] ~~`kb_doc_version`~~ **决定不做**：版本历史已经是 `kb_document` 的 `title + version` 行
      （`/documents/{id}/versions` 与 `/restore` 在用）。再建一张就是同一事实两份存储，
      回滚还要同步两处 —— 见 `plan-changes.md` D-020.1

### 4C-2（2026-12-02 完成）

- [x] **消息中心整页**：未读 / 全部两个 tab、分页、全部已读、**点开即已读**、抽屉看全文、
      「去看关联单据」按 `biz_type` 跳对应页面（跳之前查菜单码，没权限就置灰并说明）。
      **不挂菜单码**、路由 `hidden`——`plan.md` 写的就是"菜单外的消息中心"，
      侧栏不出现，入口是铃铛上的「查看全部」（见 `plan-changes.md` D-021.4）
- [x] **批量导入导出**：客户 + 物料两个模板。下载模板 / 上传 / 逐行校验 / 错误行回报 / 导出 CSV，
      全部走 `/io` 下三组接口；**不新开菜单码**（客户跟 `crm:customer`、物料跟 `md:item`），
      按钮放在各自业务页（D-021.5）

### 4C-2 证据（2026-12-02）

| 项 | 实测 |
|---|---|
| 表 / 码 / 页 / 测试 | 表 **38 不变**（无新表、无迁移）；菜单码 **30 不变**；路由页 28 → **29**（`/notice/index`）；测试 295 → **311** |
| 模板 | `GET /io/templates/customer` → 200 `text/csv; charset=utf-8`，**带 BOM**，第一行是 `#` 开头的说明；物料模板**没有库存列**，说明里写清"库存只能由收货 / 撤销累加" |
| 导入成功 | 2 行干净文件 → `imported=2`；客户归属 = 当前登录人，`is_public=false`（用例 `test_import_customers_goes_to_me` 拿 `admin` 的 id 断言） |
| 错误行回报 | 3 行文件（第 3 行缺客户名、第 4 行等级写 `Z`）→ `imported=0, error_count=2`，逐行给出**行号 + 列 + 原因** |
| 整批不写 | 同上：库里一条没进（用例断言客户数不变） |
| 列不匹配 | 缺列 → 400「模板缺少列：电话…」；多出「微信号」→ 400「不认识的列」；物料表头写「库存数量」→ 400「模板里不能有「库存数量」列：库存数量只能由收货 / 撤销收货的流水累加，不能导入」 |
| 编码 | UTF-8、UTF-8 BOM、GBK（gb18030）三种都能导；都解不开才 400（用例 `test_gbk_file_is_accepted`） |
| 公式注入 | 导出给 `=`/`+`/`-`/`@` 开头的单元格前缀 `'`，导入时剥掉——`test_export_escapes_formulas_and_import_unescapes` 走完 round-trip：`=1+1` 出去还是 `=1+1` 回来 |
| 尺寸 / 行数 | > 1 MB → 400；> 2000 行 → 400（用例 `test_oversized_file_is_rejected`） |
| 判重 | 物料按编码：文件内重复、库里已存在都拦（`IT-001` 不会被改名覆盖）；**客户不判重**——探针连传两次得到 4 条，这是设计（D-021.6） |
| 权限 | `sales01` 导物料 → 403「缺少功能权限：md:item」；`buyer01` 下客户模板 → 403。页面按钮按码显隐（客户页看 `crm:customer`，库存页看 `md:item`） |
| 审计 | 导入写 `sys_oper_log`：`module=io / action=import_customer / detail=客户导入成功 2 行`（用例 `test_import_is_audited`） |
| 消息中心 | 铃铛面板 2 条未读 → 整页「未读」tab 2 条；点开一行抽屉显示全文，**角标当场从 2 变 0**（自定义事件，不等 60 秒轮询）；「全部已读」后未读清空 |
| 跳业务 | 从「客户跟进提醒」（`agent_task`）点「去看关联单据」→ 真的跳到 `/agent/tasks` |
| 下载 / 导出（真机） | 点页面上的「下载模板」「导出」，后端访问日志分别是 `GET /api/v1/io/templates/customer -> 200`、`GET /api/v1/io/exports/customer -> 200` |
| **没截到的** | ① **导入结果表格**：浏览器工具驱动不了 OS 原生"选文件"对话框（`input[type=file]` 是隐藏元素，`fill` 打不进去）。界面只验证到"弹窗 + 规则说明 + 拖拽区"，接口行为用 `.scratch/io_probe.py` 打同一接口验证（输出见下）；② 无权限时「去看关联单据」置灰的分支（要造"收件人缺目标菜单码"的消息，库里消息收件人都是 admin） |
| 截图 | `notice-bell-panel.png`、`notice-center.png`、`notice-detail.png`、`notice-read-all.png`、`import-dialog.png`、`import-customers.png` |

导入导出探针的真实输出（`backend/.scratch/io_probe.py`，跑在真服务上）：

```
模板: 200 text/csv; charset=utf-8 BOM
    # 客户导入模板 · 必填：客户名称；等级填 A/B/C/D，留空默认 C；本行以 # 开头，不会被导入
    客户名称,公司名称,电话,标签,等级（A/B/C/D）,备注

有错行: 200 {'kind': 'customer', 'total': 3, 'imported': 0, 'error_count': 2,
        'errors': [{'row': 3, 'column': '客户名称', 'message': '必填'},
                   {'row': 4, 'column': '等级（A/B/C/D）', 'message': '等级只能是 A / B / C / D'}]}
干净文件: 200 {'kind': 'customer', 'total': 2, 'imported': 2, 'error_count': 0, 'errors': []}
重复上传: 200 2 条（客户不判重，符合预期）
物料带库存列: 400 模板里不能有「库存数量」列：库存数量只能由收货 / 撤销收货的流水累加，不能导入

导出: 200 attachment; filename="customer_20261201_1754.csv" 3 行
    客户名称,公司名称,电话,标签,等级（A/B/C/D）,备注
    杭州云帆科技,杭州云帆科技有限公司,13800000101,展会获客,A,2026 展会认识
    张伟,杭州明远机械有限公司,13800000001,"老客户,复购",A,年度框架协议已签，关注铜件价格波动

sales01 导物料: 403 缺少功能权限：md:item
```

（注意导出里 `"老客户,复购"` 被加了引号——逗号在 CSV 里必须转义；这一行也是"导出列 = 导入模板列"的证据。）

### 4C-1 证据（2026-12-01）

| 项 | 实测 |
|---|---|
| 表数 | 36 → **38**；菜单码 29 → **30**（`inv:warn`）；测试 285 → **295** |
| 迁移 | `0012_stock_warn_kb_history.py`；`_ALL_TABLES` 同步到 38 张 |
| 台账行为 | 扫一次：`created=2 / open=2`（IT-002 90/100、IT-003 45/50）；再扫：`created=0 / updated=2`（幂等） |
| 系数真生效 | 把 `stock.warn_ratio` 改成 **0.5** → 两个都不算低 → `closed=2`，两条 `closed_at` 有值、行不删 |
| 同口径 | `/inv/low-stock`（现算）与台账 `status=open` 集合一致；系数改 2.0 后两边一起变大 |
| 问答历史 | 问一句「撤销收货需要满足什么条件？」→ 抽屉里出现 1 条：已回答、依据 2 条、**16765 ms**（本地 CPU 检索+精排的真实耗时，不美化） |
| 拒答也记 | 无文档时 `/ask` 拒答，历史里仍有一条 `rejected=true, reason=no_hits, hit_count=0` |
| 权限 | `sales01` 无 `inv:warn` → 扫/看都 403；无 `kb:ask` → 历史 403（没问过就不该有入口） |
| 审计 | 扫描写一条 `sys_oper_log`：`module=inv / action=scan_stock_warn`，`detail` 含「新增 2、更新 0、自动收口 0」 |
| 截图 | `stock-warns.png`、`kb-history.png` |


## 4D · 加固与交付

- [x] 附件安全：**magic bytes 嗅探**（扩展名不可信）+ docx 压缩炸弹/条目数/压缩比 + pdf 页数上限
- [x] 依赖扫描：`pip-audit`（后端 1 个包 → 已修）+ `pnpm audit --prod`（9 → 3 条，剩下两条不修）
- [x] E2E（Playwright）：登录 → 建申请 → 提交 → 审批 → 收货 → 回列表确认已收货（**不进 CI**，见 D-022）
- [x] 迁移回滚演练：38 张 → `downgrade base` → 0 张 → `upgrade head` → 38 张（本地人工演练，CI 每轮也跑）
- [x] 三容器 compose（api / db / web）+ `bootstrap.sh` / `smoke.sh` / `bench.sh`
- [x] **2C2G 实测**：冷启动 18 s、稳态内存 ≈97 MiB、问答 171 ms（详见下表与 `README.md`）
- [x] `README.md` 重写（定位 / 截图 / 一条命令 / 实测数据 / **已知限制**）

### 4D 证据（2026-12-02）

| 项 | 实测 |
|---|---|
| 附件护栏 | 用例 7 条（`tests/test_kb_guard.py`）：PDF 伪装 docx、ZIP 伪装 pdf、二进制伪装 txt、无 `word/document.xml`、10 MB→几十 KB 的压缩炸弹、301 页 pdf 全部被拒；**正常 docx 仍能解析** |
| 卷备份 | **不适用**：`kb_document` 只存解析后的 `content`，原始文件不落盘，没有文件卷 |
| 后端依赖 | `pip-audit`：`pytest 8.4.2` 有 PYSEC-2026-1845 → 升 9.2.0（连带 `pytest-asyncio` 1.5.0），319 条用例全绿 |
| 前端依赖 | `pnpm audit --prod`：9 条（2 high / 5 moderate / 2 low）→ **3 条 moderate**；`vue` 3.5.46、`vue-i18n` 11.4.24 修掉两条 high 与全部 low |
| 未修的依赖 | `echarts <6.1.0`（跨大版本）、`element-plus ≤2.11.0`（上游无补丁）、`i18next`（未使用）；理由见 D-024 |
| 迁移演练 | `业务表 38 张；alembic_version=['0012']` → `downgrade base` → `0 张；[]` → `upgrade head` → `38 张；['0012']` |
| 三容器 | `eaw-db` / `eaw-api` / `eaw-web` 全 healthy；库与 api 只绑 `127.0.0.1`，公网只露 web |
| 部署自检 | `deploy/smoke.sh` 全绿：静态页 200 / nginx healthz 200 / api healthz 200 / 登录经反代 200 / 未登录 401 |
| 2C2G 实测 | 机器 **2 vCPU / 1.575 GiB / 40 GB**（不是整数 2G，比验收线更紧）：冷启动 **18 s**；稳态 api 69 MiB + db 25 MiB + web 3 MiB ≈ **97 MiB**；问答 **171 ms**（关键词兜底，明确拒答 `no_reranker`） |
| E2E | 本地：15.4 s 绿；**部署环境（`EAW_E2E_BASE_URL=http://120.24.67.82:8080`）：12.0 s 绿** |
| 截图 | `deploy-login.png`、`deploy-workbench.png`（服务器上登录后进工作台，数据齐全） |
| **没做到的** | ① 服务器上知识库问答**一律拒答**（无精排分就不断言，见"已知限制"）；② 依赖还剩 3 条 moderate 未修（两条上游无解/跨大版本） |


## 门槛

- [x] 期四的表全部落地（**6 张：`sys_config` / `sys_oper_log` / `agent_config` / `agent_exec_record` /
      `inv_stock_warn` / `kb_chat_history`**；`kb_doc_version` 决定不做，见 D-020.1），
      `upgrade head` / `downgrade` 可回滚，`_ALL_TABLES` 同步 —— 38 张，本地演练 38→0→38，CI 每轮跑
- [x] 新页面都真机点过：成功路径 + 一条失败路径（403 / 校验错 / 停用 / 无权限置灰）
- [x] 新机器上 `docker compose up` 一条命令起来（`deploy/bootstrap.sh`），灌完种子就有完整演示数据
- [x] 断网 / 无模型 key 时功能不塌：规则降级 `provider=rule`、知识库退关键词并**明确拒答**
- [x] 2C2G 上内存实测 ≤ 600 MB：**≈97 MiB**（api 69 / db 25 / web 3），机器是 2 vCPU / 1.575 GiB
- [x] E2E 关键路径全绿（本地 15.4 s；部署环境 12.0 s）
- [x] CI 全绿（lint / test / 迁移升降级 / 前端构建）

## 证据

- 4A：`docs/evidence/phase4/settings-*.png`
- 4B：`docs/evidence/phase4/agent-*.png`
- 4C-1：`docs/evidence/phase4/stock-warns.png`、`kb-history.png`
- 4C-2：`docs/evidence/phase4/notice-*.png`、`import-*.png`
- 4D：`docs/evidence/phase4/deploy-login.png`、`deploy-workbench.png`（部署环境真机）

