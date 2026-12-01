import { defineConfig, devices } from '@playwright/test'

/**
 * E2E 只跑**人工业务链**这一条（plan-changes D-022）：登录 → 建申请 → 提交 → 审批 → 收货。
 *
 * 不进 CI：CI 装浏览器 100+ MB、每次多 3~5 分钟，对单人项目是净负担。
 * 跑之前要有真服务：`pnpm dev`（前端 4000）+ 后端 8000 + 已重灌的演示库。
 *
 *   pnpm e2e                # 默认打 http://localhost:4000
 *   EAW_E2E_BASE_URL=http://<服务器IP>/ pnpm e2e    # 打部署好的环境
 */
export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  expect: { timeout: 10_000 },
  // 一条链跑到底，不并发：多个用例同时写同一个演示库会互相打翻
  workers: 1,
  fullyParallel: false,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: process.env.EAW_E2E_BASE_URL || 'http://localhost:4000',
    locale: 'zh-CN',
    timezoneId: 'Asia/Shanghai',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure'
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }]
})
