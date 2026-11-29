# STATUS

> 更新于 2026-11-29。滚动覆盖，不追加历史。目标：10 秒读完。

## 接手清单（上下文压缩后从这里开始）

1. 读 `AGENTS.md`（红线 + §5 环境陷阱）→ 本文件 → `docs/plan.md` §1/§12 → `docs/phases/phase2.md`
2. **下一步只有一件：初始化前端**。后端 API 全部可用，`/docs` 可直接看
3. 动手前先跑一遍确认环境没坏：
   ```powershell
   cd repo\deploy; docker compose up -d db        # Docker Desktop 要先启动
   cd ..\backend; uv run pytest -m "not db"       # 不连库的快速自检
   uv run pytest                                  # 全量 93 passed，约 100 秒
   ```
4. 前端第一条命令：`git ls-remote --tags` 找 `vue-element-plus-admin` 的 **v2.10.0 对应 commit**，
   **锁 commit 不要跟 main**（main 已跳到 3.1.0 新栈，与本项目锁定的 Vue 3.5 / Vite 6 不一致）

## 现在在哪

**期一已封口（2026-11-29）。期二后端部分已完成：网关、6 个工具、台账、问答、草稿与确认协议。**

`docs/phases/phase1.md` 的任务与门槛**全部勾掉**（含备份恢复演练），文件已标记封口，不再追加；
新内容进 `phase2.md`。

**远程仓库已建立并推送**：<https://github.com/ColdZeda/enterprise-ai-workbench>（public）。
**CI 连续五次实跑 success**（run #1–#5，含 93 个测试与迁移升/降/升）。

已完成：

- **工程基线**：PG 16.16 + pgvector 0.8.7（`eaw-db`）；FastAPI 0.165 + SQLAlchemy 2.0.58 异步
  + Alembic 1.20；配置分层、信封、全局异常、trace_id、日志脱敏；迁移升降真回滚；
  ruff / mypy strict / pytest / CI workflow
- **认证与权限**：PyJWT（单算法 + 6 claim 强制）+ httpOnly cookie + CSRF 三道 + `token_version`
  会话撤销 + 登录限流；组织四表；菜单码 `require_menu()`；数据范围 `apply_scope()` / `ensure_visible()`
- **采购链**：12 张表；申请→审批→整单收货→库存→应付；撤销收货三条件；
  `fin_payment` 空表提前建（撤销判定要用）
- **AI 层**：网关（4 条降级路径）+ 6 个工具（4 read + 2 draft，无 write）+ `ai_action` 台账
  + 规则引擎 + 草稿（payload/snapshot/version/diff/basis/stale）+ 确认协议（幂等/409/重验权限）
- **17 张表、93 个测试全绿**，ruff / mypy strict（65 文件）干净

未做：

- **前端一行没有**（`frontend/` 只有占位 README）——这是期二唯一剩的部分
- 期二门槛还差一条：「无 key 时浮层切成建议卡 + 表单，演示动线不变」，后端动线已通，
  要等界面做完才成立

## 下一步

期二最后一段（前端），顺序：

1. `vue-element-plus-admin` **v2.10.0 锁 commit** 起项目（不跟 main，main 已跳到 3.1.0 新栈）
2. 登录页（httpOnly cookie + CSRF 双重提交的对接）
3. 待审草稿箱（列表 + 依据展开 + 字段级 diff + 确认/驳回）
4. AI 动作详情页（工具链 + 参数 + token/耗时）
5. 全局助手浮层；无 key 时切成「建议卡 + 表单」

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
| 接口 | `/assistant/{ask,actions,scenes,drafts}` | 93 个测试 |

## 卡点

无。远程仓库、CI、备份演练都已闭环。

## 已定决策摘要（全文在 `docs/plan.md` §12，共 26 条）

| 主题 | 决定 |
|---|---|
| 后端 | Python 3.12 + FastAPI + SQLAlchemy 2.0（异步） + Alembic |
| 数据库 | **PostgreSQL 16 + pgvector，唯一存储，无 SQLite** |
| 前端 | Vue 3.5 + Vite 6 + Element Plus 2.9，起点 **vue-element-plus-admin v2.10.0（锁 commit）** |
| 认证 | PyJWT + httpOnly cookie + CSRF + 会话撤销；撤销粒度 = **该用户全部设备**（单设备要新表，未做） |
| P0 范围 | **采购链**：申请 → 单级审批 → 整单收货 → 库存 → 应付 |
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
| 演示账号 | `admin` / `buyer01` / `sales01` / `wh01`，口令 `Eaw@2026demo` |
| 种子数据 | 4 部门 / 4 角色 / 4 账号 / 3 供应商 / 8 物料（2 低库存）/ 2 历史单 / 5 流水 / 2 应付（1 逾期） |
| Python | uv 托管 3.12.13（PATH 上的 `python` 是 3.13.9，**别用它**） |
| 测试 | `uv run pytest`（93 条，约 100 秒）；`uv run pytest -m "not db"` 不连库、秒级 |
| 提交 | 最新 `988743e`；`main` 与 origin 同步 |
| 已知坑 | 见 `AGENTS.md` §5（5 条，都踩过） |
