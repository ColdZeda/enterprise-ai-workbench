# STATUS

> 更新于 2026-11-29。滚动覆盖，不追加历史。目标：10 秒读完。

## 现在在哪

**期一进行中。工程基线 ✅、认证与权限 ✅，下一步做采购链。**

仓库 `repo\` 已 `git init`（`main`），远程仓库尚未创建、未 push。

已完成：

- **工程基线**：PostgreSQL 16.16 + pgvector 0.8.7（容器 `eaw-db`）；FastAPI 0.165 + SQLAlchemy
  2.0.58 异步 + Alembic 1.20（async env）；配置分层、信封、全局异常、trace_id、日志脱敏；
  迁移升降真回滚；ruff / mypy strict / pytest / CI workflow 齐全
- **认证与权限**：PyJWT（固定 alg/iss/aud，强制 6 个 claim）+ httpOnly cookie + CSRF 三道
  （双重提交 / Origin / Fetch-Metadata）+ `token_version` 会话撤销 + 登录限流；
  组织四表（`enterprise` / `sys_dept` / `sys_role` / `sys_user`）+ 菜单码 `require_menu()`
  + 数据权限 `apply_scope()`；种子数据 4 部门 / 4 角色 / 4 账号
- **测试 48 passed**，含越权负向用例（列表 / 详情 / 写操作三类）

未开始：

- 采购链 9 张表与三条事务（收货、撤销收货）
- `ai_action` / `ai_draft` 空表
- 前端（`frontend/` 只有占位 README；`/api/v1/auth/*` 已可用，可以起步了）

## 下一步

1. **采购链表**：`md_supplier`、`md_item`、`pr_request`、`pr_request_item`、`pr_approval`、
   `pr_receipt`、`pr_receipt_item`、`inv_movement`、`fin_payable`（+ `ai_action`/`ai_draft` 空表）
2. **三条事务**：提交审批 / 收货（收货+明细+锁物料+库存+流水+应付，同一事务）/ 撤销收货（三条件）
3. **单号原子发号**：`PR-YYYYMMDD-0001`，禁用 `COUNT(*)+1`
4. 补采购链的越权负向测试，期一门槛才能全勾

## 卡点

无技术卡点。

## 已定决策摘要（全文在 `docs/plan.md` §12，共 26 条）

| 主题 | 决定 |
|---|---|
| 后端 | Python 3.12 + FastAPI + SQLAlchemy 2.0（异步） + Alembic |
| 数据库 | **PostgreSQL 16 + pgvector，唯一存储，无 SQLite** |
| 前端 | Vue 3.5 + Vite 6 + Element Plus 2.9，起点 **vue-element-plus-admin v2.10.0（锁 commit）** |
| Node | 24 LTS，三处锁同版本 |
| 认证 | PyJWT + httpOnly cookie + CSRF + 会话撤销（**不用 python-jose**） |
| 会话撤销 | `sys_user.token_version`，**粒度 = 全部设备**（单设备要新表，未做，见 D-004.1） |
| P0 范围 | **采购链**：申请 → 单级审批 → 整单收货 → 库存 → 应付 |
| 库存 | 存余额 `stock_num` + 流水留 `before/after`，每日校验只告警不自动修 |
| 纠错 | 未付款整单撤销（反向流水 + 应付 void）；部分付款后不自动撤销 |
| AI 工具 | 期二 5–6 个，**无 write / 无 delete / 无 approve**，策略由服务端 registry 决定 |
| 草稿 | 客户端只提交 `draft_id + version + idempotency_key`；冲突 409 |
| DAG / 三单匹配 | 都不做；改「申请—收货—应付核对」 |
| 工时 | 565 / 700 / 900 三档 |
| 远程仓库 | **GitHub 为主 + Gitee 国内镜像**（尚未创建） |

## 环境事实（本机现状）

| 项 | 值 |
|---|---|
| DB 容器 | `eaw-db`（`pgvector/pgvector:pg16`），5432，卷 `eaw-pgdata`；Docker Desktop 需手动启动 |
| API 端口 | 8000 |
| 演示账号 | `admin` / `buyer01` / `sales01` / `wh01`，口令 `Eaw@2026demo` |
| Python | uv 托管 3.12.13（PATH 上的 `python` 是 3.13.9，**别用它**） |
| 依赖安装 | `uv sync`；镜像 `pypi.tuna.tsinghua.edu.cn` |
| Docker 镜像 | Hub 直连失败，走 `docker.m.daocloud.io` 拉后 `docker tag` |
| 已知坑 | ①配置文件必须纯 ASCII（D-003.1）②**不要用 shell 改源码**，会把 UTF-8 写成 GBK 乱码（D-004.11） |
