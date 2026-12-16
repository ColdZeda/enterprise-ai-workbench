# phase6 — 试用反馈：演示数据 / 个人中心 + 两条权限 403（2026-12-17）

> 前四期与期四补丁都已封口；期五（展示包）由用户自己做，不在本仓库范围。
> 2026-12-16 晚用户在已部署的演示站上试用，发来截图提了一批问题，这是在那之后新开的一期（编号接着叫期六）。
> 先做「演示数据与个人中心回显」（D-040，提交 `70c03d2`）；2026-12-17 用户确认后，续做两条权限 403
> （D-041 / D-042）。**用户已验收本地 demo（2026-12-17 01:12）**。
> **收尾结果：提交 `45092a3` → CI [run 49856574401](https://github.com/ColdZeda/enterprise-ai-workbench/actions/runs/49856574401)
> 双绿 → 已上线服务器。期六封口。**

## 触发：用户发现的 7 个问题

| # | 用户看到的 | 核查结论 | 状态 |
|---|---|---|---|
| F1 | 几个账号的**个人中心**资料一模一样（admin / 18888888888 / 502431556@qq.com / 超级管理员） | 属实。`PersonalCenter.vue` 里硬编码了一份 admin 的假资料；服务器 `sys_user` 的 phone / email 本来就是 NULL | **已修**（回显，D-040） |
| F2 | 点「保存」提示“修改成功”，刷新后却什么都没变 | 属实。`EditInfo.vue` 校验完只弹成功提示、不调任何接口；`EditPassword.vue` 也一样（后端 `/auth/change-password` 其实早就有） | 未修（见 candidates） |
| F3 | 头像换不了，所有人都是同一张卡通头像 | 属实。模板自带 `avatar.jpg`；`sys_user` 没有头像字段，`saveAvatar` 只 `console.log(base64)`，没有上传接口 | **已换静态头像**；上传未做 |
| F4 | 锁屏弹窗里写着「Archer」；不知道锁屏密码是什么 | 属实（模板假名）。锁屏密码**不是账号密码**：是点「锁定屏幕」时当场设的临时密码，存在浏览器 localStorage 的 `lock` 里，与服务器无关 | 未改名字；只解释 |
| F5 | 四个账号口令都是 `Eaw@2026demo` | 属实。种子 `DEMO_PASSWORD` 写死，登录页提示也写着它 | **已改** `testtest` |
| F6 | `sales01` 进「合伙人」页提示「缺少功能权限：system:user」 | 属实。`Partner/Index.vue` 的 `onMounted` 无条件调 `loadUsers()` → `GET /org/users` 要 `system:user`，销售没这个码 | **已修**（D-041 / D-042） |
| F7 | `wh01` 进「库存 → 收货」提示「缺少功能权限：md:supplier」 | 属实。`Receipts.vue` 的 `loadLookups()` 调 `GET /md/suppliers` 要 `md:supplier`，仓管没有；异常把后面的列表加载也打断了 | **已修**（D-042） |

## 已改（D-040，本地 dev；提交 `70c03d2`）

- **手机号 / 邮箱**（写进 `app/seed/__init__.py`，四个账号各不相同）：
  admin `13800000001` / `admin@example.com`；
  buyer01 `13800000002` / `buyer01@example.com`；
  sales01 `13800000003` / `sales01@example.com`；
  wh01 `13800000004` / `wh01@example.com`。
- **口令**：`DEMO_PASSWORD` → `testtest`；登录页提示 / 快速填充、`deploy/smoke.sh`、`deploy/bench.sh`、
  E2E 与相关测试里的旧口令同步改。**没有复杂度要求**——只有 ≥8 字符、≤72 字节（bcrypt）两条硬限制。
- **头像**：新画 256×256 纯黑 PNG `frontend/src/assets/imgs/avatar-solid.png`；顶栏、个人中心、锁屏页、
  锁屏弹窗四处的引用换成它，旧的 `avatar.jpg` 删除。
- **个人中心回显**：`/auth/login` 与 `/auth/me` 的 `UserProfile` 增加 `phone / email / role_names`；
  `PersonalCenter.vue` 改读 `userStore.getUserInfo`（不再用硬编码）；基本信息表单初值也映射真实值。
- **头像保存按钮**改成如实提示「头像修改还没接入」，不再假装成功（`EditInfo` / `EditPassword` 的按钮仍是旧占位，见下）。

## 2026-12-17 续修：两条权限 403（D-041 / D-042）

### sales01 的「合伙人」页（D-041）

- **直接原因**：页面的「登记业绩」要选一个员工，`onMounted` 里的 `loadUsers()` 无条件调 `GET /org/users`；
  该接口要 `system:user`，销售不该有这个员工管理权限。代码本来已退化成“只能给自己登记”，但请求发出去了，
  全局 axios 拦截器仍会弹 403 toast。
- **改法（只改前端）**：`Partner/Index.vue` 的 `loadUsers()` 开头判 `userStore.hasMenu('system:user')`，
  没有就不发请求；`users=[]` / `canPickUser=false`，登记业绩退回「我自己」。
- 改法 2（只回 `id + 姓名` 的候选人接口）不做，已记 `candidates.md` 并标「非必要」；
  不给销售 `system:user`。

### wh01 的「收货」链（D-042，三层）

- **直接原因**：为显示供应商名调 `GET /md/suppliers`（要 `md:supplier`，仓管没有），异常抛出后 `load()`
  停止，后面的「待收货」「收货单」都不加载；再往后，「待收货」借用 `GET /purchase/requests` 要
  `purchase:request`，并且仓管的数据范围是本部门，看不到采购部 / 总经办的申请。后端整单收货原本只要
  `inv:stock`，但它内部 `get_request()` 的 `ensure_visible` 也会把跨部门申请挡成 404。
- **以「收货是仓库的动作」为准，对齐 `so:ship` 的跨部门出库口径**：

1. **前端守卫止血**：`Inventory/Receipts.vue` 的 `loadLookups()` 先判 `md:item` / `md:supplier` 再请求，
   两条 lookup 用 `Promise.allSettled` 并发，任何一条失败都不打断主列表。`wh01` 不再请求
   `md:supplier`，也不再有 403 toast。
2. **供应商名由接口带**：`RequestOut` / `ReceiptOut` 增加 `supplier_name`（只读派生字段，
   SQLAlchemy `column_property` 相关子查询，不改表、不加迁移）；申请列表 / 详情 / 动作返回与收货单列表 /
   详情 / 收货 / 撤销返回都带。收货页改读 `supplier_name`，收货单列表也新增了「供应商」列。
3. **独立的仓库待收货入口**：新增 `GET /purchase/receipts/pending`
   （`require_menu(Menu.STOCK)` → `inv:stock`）：全企业 `approval_status='approved'` 且
   `receipt_status != 'full'` 的申请，不套部门数据范围，按 id 倒序分页，并批量带明细 `items`。
   `Receipts.vue` 改调这个入口；「整单收货」确认框直接用行里的 `items`，不再为拿明细去调
   `purchase:request` 的 `/requests/{id}`。
   **权限口径**：`post_receipt` 与 `reverse_receipt` 取申请时用 `get_request(..., check_scope=False)`，
   有 `inv:stock` 的仓管可以跨部门收货 / 撤销；普通申请 CRUD / 审批仍走原权限 + 数据范围，没有放大。
   没有新增表 / 迁移，也没有给 `wh01` 加 `purchase:request` / `md:supplier`，没有给 `sales01` 加 `system:user`。

## 还没改（记在 `docs/candidates.md`）

- **个人中心的写入口**：「保存」基本信息和「确认修改」口令仍只弹成功、不调接口。
  后端改密接口已有、前端 `changePasswordApi` 也导出过，只差接线。
- **头像上传 / 按用户存头像**：没有 `sys_user.avatar` 字段，也没有上传接口；现在统一一张静态纯黑图。
- **锁屏页 / 锁屏弹窗的名字**还是模板硬编码的「Archer」。
- **服务器未同步**：线上跑的还是期四补丁 D-039 那一版（旧资料、旧口令、旧头像，也没有 D-041 / D-042）。

## 验证

- 后端：`uv run pytest` 全量通过（**365 条**，原 363 + D-042 新增 2 条）；`uv run ruff check .`、
  `uv run ruff format --check .` 过；`uv run mypy app`（126 文件）干净。
- 前端：`pnpm ts:check` 过；`pnpm build` 输出 `Build successful`（仓库里仍有一些**既有**的 prettier
  告警，非本轮修改文件）。
- 新增的 2 条后端用例：`tests/test_purchase_chain.py` 的
  `test_wh01_pending_receipts_are_company_wide_with_supplier_name`（wh01 用 inv:stock 看到外部门申请、
  列表/详情/收货/撤销都带 `supplier_name`、能收能撤，申请列表 `/purchase/requests` 仍 403）与
  `test_pending_receipts_requires_stock_menu`（sales01 调待收货入口 403）。
- **真浏览器逐账号验收**（Playwright，`http://localhost:3730`，1440×900）：
  - `sales01` → 合伙人页：网络里只有 `/partner/performances?page=1&page_size=10` 200；**没有**
    `/org/users`、没有 403、没有权限 toast。「登记业绩」弹窗的合伙人下拉是 disabled 且显示「我自己」；
    点「登记」后 toast 为「已登记，并生成一条待结算流水」。
  - `wh01` → 库存→收货：网络里只有 `md/items` 与 `/purchase/receipts/pending` 200；**没有**
    `/md/suppliers`、没有 `/purchase/requests`、没有 403 / 权限 toast。待收货（1）列出
    `PR-20261217-0003`，供应商显示「宁波恒达五金有限公司」；点整单收货，确认框显示
    `IT-001 内六角螺丝 M6 × 3.000`；确认后 toast「已生成收货单 RC-20261217-0003」、待收货（0）；
    收货单列表出现该单及供应商；点撤销收货成功后 toast「已撤销」、状态「已撤销」，待收货回到（1）。
  - 验证后已重灌，并**另外留了一张已批准未收货的 `PR-20261217-0003`**（buyer01 提的，SUP-001 / IT-001 × 3）
    给 wh01 登录后直接点收货；它不是种子，`reset_demo.py --yes` 会清掉。当前 dev 还是 4 账号 / 6 篇 /
    42 块（全部 remote 向量化）。

## 证据（`docs/evidence/phase6/`）

| 截图 | 说明 |
|---|---|
| `login.png` | 登录页提示改成「演示账号（口令 testtest）」 |
| `personal-admin.png` / `personal-buyer01.png` / `personal-sales01.png` / `personal-wh01.png` | 四个账号各自的个人中心：昵称、手机号、邮箱、所属角色都是自己的，头像是纯黑圆图 |
| `sales01-partner.png` | sales01 合伙人页的「业绩」tab：页面正常、没有权限 toast（无 `/org/users` 请求） |
| `sales01-performance-dialog.png` | 「登记业绩」弹窗：合伙人下拉禁用，显示「我自己」 |
| `wh01-receipts-pending.png` | wh01 的待收货（1）：`PR-20261217-0003`，供应商「宁波恒达五金有限公司」，无权限提示 |
| `wh01-receive-confirm.png` | 整单收货确认框：明细「IT-001 内六角螺丝 M6 × 3.000」来自待收货行自带 `items` |
| `wh01-receipts-after-receive.png` | 收货成功 toast「已生成收货单 RC-20261217-0003」，待收货（0） |
| `wh01-receipts-list.png` | 收货单列表（新增供应商列）：新单 `RC-20261217-0003`、供应商「宁波恒达五金有限公司」 |
| `wh01-receipts-reversed.png` | 撤销后：该单状态「已撤销」、toast「已撤销」；随后切回待收货为（1） |

> 截图是本地 Playwright（Chromium，1440×900）逐账号登录后截的，`localhost:3730`，不是服务器上的画面。

## 上线（2026-12-17）

- **提交**：`45092a3`（`fix: 期六续——合伙人页与仓管收货链的 403 修复`）已推 `origin` + `gitee`；
  CI [run 49856574401](https://github.com/ColdZeda/enterprise-ai-workbench/actions/runs/49856574401) 双 job 成功：
  frontend 01:14:57→01:16:00（63 秒）、backend 01:14:58→01:20:44（5 分 46 秒）。
- **服务器同步**：本地 `docker compose build api web`（api 457 MB / web 77.9 MB）→ `docker save` → gzip（128 MB）→ scp →
  服务器 `docker load`；`~/eaw` 换成 `45092a3` 的 `git archive`（`deploy/.env` 保留），
  `docker compose up -d --remove-orphans --force-recreate api web`。三容器 healthy；`alembic current = 0013`
  （本轮没有迁移）；部署前 `pg_dump` 备份 `/root/eaw-before-phase6.sql`（747K）。
- **服务器演示数据对齐 D-040**：部署前 4 个账号的 phone / email 还是 NULL、口令还是旧的。部署后在 api 容器里
  `python scripts/reset_demo.py --yes --force`（清 38 张表 / 5 序列，保留 1 条 `is_secret` 配置）+
  `python scripts/kb_reseed.py`（6 篇 / 42 块，`vector_status=1`）；`bash deploy/smoke.sh` 五项全过
  （首页 200 / nginx healthz 200 / api healthz 200 / `testtest` 登录 200 / 未登录 401）。
- **公网验证**（`http://120.24.67.82:8080`）：
  - 旧口令 401；admin / `testtest` 登录 200，`/auth/me` 手机号 `13800000001`、邮箱 `admin@example.com`、
    `role_names` 为 `['管理员']`；`sales01` 调 `/purchase/receipts/pending` 仍 403。
  - buyer01 建并审批 `PR-20261217-0003`（SUP-001 / IT-001 × 3）；wh01（`inv:stock`、仓储部）待收货（1）看得到它，
    带 `supplier_name` 与 `items`；收货生成 `RC-20261217-0003`，撤销成功，待收货恢复（1）。
  - 公网 Playwright：`sales01` 合伙人页只发 `/partner/performances` 200，**无 `/org/users`、无 403**；
    `wh01` 收货页只发 `/purchase/receipts/pending` + `/md/items` 200，**无 `/md/suppliers`、无 `/purchase/requests`、无 403**。
  - 服务器也留了 1 张已批准未收货的 `PR-20261217-0003` 给 wh01 演示；README 未改（用户明确不用）。

**期六到此封口。**
