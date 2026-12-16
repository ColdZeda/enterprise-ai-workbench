# phase6 — 试用反馈：演示数据与个人中心（2026-12-17）

> 前四期与期四补丁都已封口；期五（展示包）由用户自己做，不在本仓库范围。
> 2026-12-16 晚用户在已部署的演示站上试用，发来截图提了一批问题，
> 这是在那之后**新开的一期**（编号接着叫期六）。这一期先修「看得见的演示数据」，
> 权限问题只分析、不改代码。

## 触发：用户发现的 7 个问题

| # | 用户看到的 | 核查结论 | 这轮 |
|---|---|---|---|
| F1 | 几个账号的**个人中心**资料一模一样（admin / 18888888888 / 502431556@qq.com / 超级管理员） | 属实。`PersonalCenter.vue` 里硬编码了一份 admin 的假资料；服务器 `sys_user` 的 phone / email 本来就是 NULL | **已修**（回显） |
| F2 | 点「保存」提示“修改成功”，刷新后却什么都没变 | 属实。`EditInfo.vue` 校验完只弹成功提示、不调任何接口；`EditPassword.vue` 也一样（后端 `/auth/change-password` 其实早就有） | 未修 |
| F3 | 头像换不了，所有人都是同一张卡通头像 | 属实。模板自带 `avatar.jpg`；`sys_user` 没有头像字段，`saveAvatar` 只 `console.log(base64)`，没有上传接口 | **已换静态头像**；上传未做 |
| F4 | 锁屏弹窗里写着「Archer」；不知道锁屏密码是什么 | 属实（模板假名）。锁屏密码**不是账号密码**：是点「锁定屏幕」时当场设的临时密码，存在浏览器 localStorage 的 `lock` 里，与服务器无关 | 未改名字；只解释 |
| F5 | 四个账号口令都是 `Eaw@2026demo` | 属实。种子 `DEMO_PASSWORD` 写死，登录页提示也写着它 | **已改** `testtest` |
| F6 | `sales01` 进「合伙人」页提示「缺少功能权限：system:user」 | 属实。`Partner/Index.vue` 的 `onMounted` 无条件调 `loadUsers()` → `GET /org/users` 要 `system:user`，销售没这个码 | 未修（见下） |
| F7 | `wh01` 进「库存 → 收货」提示「缺少功能权限：md:supplier」 | 属实。`Receipts.vue` 的 `loadLookups()` 调 `GET /md/suppliers` 要 `md:supplier`，仓管没有；异常把后面的列表加载也打断了 | 未修（见下） |

## 已改（2026-12-17，本地 dev；决策见 `plan-changes.md` D-040）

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

## 还没改（记在 `docs/candidates.md`）

- **个人中心的写入口**：「保存」基本信息和「确认修改」口令仍只弹成功、不调接口。
  后端改密接口已有、前端 `changePasswordApi` 也导出过，只差接线。
- **头像上传 / 按用户存头像**：没有 `sys_user.avatar` 字段，也没有上传接口；现在统一一张静态纯黑图。
- **锁屏页 / 锁屏弹窗的名字**还是模板硬编码的「Archer」。
- **`sales01` 合伙人页的 403**：页面无条件拉 `/org/users`（要 `system:user`），销售没有 → 全局 axios
  拦截器弹 toast。功能没坏（「登记业绩」里只能选自己），但提示不该出现。
- **`wh01` 收货页不通**：`md:supplier` 403 让 `load()` 中断；就算过了这关，「待收货」还要
  `purchase:request`，且数据范围是本部门（仓储部）看不到采购部 / 总经办的申请。
  后端「整单收货」接口只要 `inv:stock`（他有）——「仓管负责收货」的意图在，周边读权限没配套。
- **服务器未同步**：线上跑的还是期四补丁 D-039 那一版（旧资料、旧口令、旧头像）。

## 两个权限问题怎么改（只给方案，这轮没动代码）

### sales01 的「合伙人」页

- **直接原因**：页面的「登记业绩」要选一个员工，`onMounted` 里 `loadUsers()` 无条件调 `GET /org/users`。
  `/org/users` 的准入是 `system:user`——员工管理权限，不该给销售。代码已经退化成“只能给自己登记”，
  但请求发出去了，全局拦截器照样弹错。
- **改法**：
  1. 前端 `loadUsers()` 前判 `hasMenu('system:user')`，没有就不请求（`users=[]`，用回“我自己”的默认项）；
  2. 想让有 `partner:performance` 的人也能给别的合伙人登记时，再考虑后端加一个**只回
     id + 姓名**的候选人接口，别复用员工列表（那会连带出手机号、邮箱）。

### wh01 的「收货」页

- **直接原因**：页面为了显示供应商名调 `GET /md/suppliers`（要 `md:supplier`，仓管没有），
  异常被抛出后 `load()` 停止，后面的「待收货」「收货单」都不加载。再往后，「待收货」调
  `GET /purchase/requests` 要 `purchase:request`，并且数据范围（本部门）也看不到采购部 / 总经办的申请。
- **改法（分三层）**：
  1. 前端先止血：`loadLookups()` 里没有 `md:supplier` 就不请求；单条 lookups 失败别打断主列表
     （当前 `load()` 直接 `await` 没有兜底）；
  2. 供应商名的来源：让申请 / 收货接口直接返回 `supplier_name`（快照或 join），或加一个只回名字的只读接口——
     不要为了“显示名字”给仓管整个供应商主数据权限；
  3. 「待收货」列表单独给一个以 `inv:stock` 为准的入口（如 `/purchase/receipts/pending`，全企业的已批准未收货单），
     不借用要 `purchase:request` + 本部门范围的采购申请列表。这个要改后端权限口径，需单独确认。

## 验证

- 本机 `http://localhost:3730`，四个账号 `testtest` 登录成功（旧口令 401）；
- 四个账号的个人中心文字逐个正确（姓名 / 手机 / 邮箱 / 角色），头像为纯黑；
- `test_me_after_login` 增加 `phone / email / role_names` 断言；`pytest` 363 passed；ruff / mypy / `pnpm ts:check` / `pnpm build` 过；
- 本轮只改了本地 dev 与仓库，**没有部署服务器**。

## 证据（`docs/evidence/phase6/`）

| 截图 | 说明 |
|---|---|
| `personal-admin.png` / `personal-buyer01.png` / `personal-sales01.png` / `personal-wh01.png` | 四个账号各自的个人中心：昵称、手机号、邮箱、所属角色都是自己的（不再是同一份 admin），头像是纯黑圆图 |
| `login.png` | 登录页提示改成「演示账号（口令 testtest）」 |

> 截图由本机 Playwright 逐个账号登录后截的（`localhost:3730`，1440×900），不是服务器上的画面。
