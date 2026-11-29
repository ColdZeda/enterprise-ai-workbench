# frontend — 企业 AI 工作台（Web 控制台）

Vue 3.5 + Vite 6 + Element Plus 2.9 + Pinia + TypeScript。
脚手架取自 `vue-element-plus-admin` **v2.10.0（commit `a65b3f5`）** 的一次性快照，
删掉了它的 mock 与全部演示页，保留布局、标签页、i18n、主题与通用组件。
本项目与模板仓库**没有代码同步关系**，所以要升级只能重新对照（见 `../docs/plan-changes.md` D-008.1）。

## 跑起来

```powershell
pnpm install
pnpm dev            # http://127.0.0.1:4000 ，/api 代理到 127.0.0.1:8000
```

后端要先起（`cd ..\backend; uv run uvicorn app.main:app --port 8000`），
否则登录页能打开但登录会失败。演示账号口令是 `Eaw@2026demo`。

## 提交前必过

```powershell
pnpm ts:check       # vue-tsc，类型必须干净
pnpm build          # 生产构建
```

## 目录约定

| 路径 | 说明 |
|---|---|
| `src/axios/` | 请求层：cookie 鉴权 + CSRF 双重提交；**没有 Authorization 头** |
| `src/api/` | 按域分模块（`auth` / `assistant` / `workbench`），类型与后端 schema 一一对应 |
| `src/router/index.ts` | `meta.menu` 写后端菜单码；准入逻辑在 `src/utils/menuRoute.ts` |
| `src/permission.ts` | 路由守卫：身份校验 → 按菜单码建路由 |
| `src/store/modules/user.ts` | 身份 + 菜单码 + 数据范围；**不存 token** |
| `src/views/Workbench/` | 待办工作台 |
| `src/views/Ai/` | 待审草稿箱、AI 动作台账 |
| `src/components/Assistant/` | 全局助手浮层（挂在 Layout 上，登录后所有页面可用） |

改菜单准入时记住两件事：后端 `app/core/menus.py` 加码，前端 `meta.menu` 写同一个字符串。
