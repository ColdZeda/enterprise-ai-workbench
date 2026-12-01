import { expect, test, type Locator, type Page } from '@playwright/test'

/**
 * 人工业务链一条：登录、建采购申请、提交、审批通过、整单收货、回列表确认已收满。
 *
 * 为什么只做这一条（plan-changes D-022）：
 * - 付款幂等、AI 草稿确认协议各有专门用例与真机截图，E2E 再跑一遍收益很低；
 * - E2E 真正能守住的是"界面选择器与流程没断"——建单这一步把表单、下拉、明细行全走了一遍。
 *
 * 断言一律**回列表看服务端状态**，不在抽屉里看：抽屉里的详情是打开那一刻的快照，
 * 提交/审批之后它不会自己刷新，容易把"操作成功但界面没刷"误判成失败。
 */

const PASSWORD = 'Eaw@2026demo'
const MARK = `E2E-${Date.now().toString().slice(-6)}`

/**
 * 选一个下拉项。
 *
 * Element Plus 的下拉挂在 body 末尾，且每个 ElSelect 都留一个（隐藏的）popper，
 * 所以必须锁定"当前可见的那个 popper"，直接选全局 item 会撞上隐藏的那份。
 */
async function pickFirstVisibleOption(page: Page, index = 0) {
  const popper = page.locator('.el-select__popper:visible').last()
  const options = popper.locator('.el-select-dropdown__item')
  await expect(options.first()).toBeVisible()
  await options.nth(index).click()
  await expect(popper).toBeHidden()
}

async function findRow(page: Page, text: string) {
  const row = page.locator('.el-table__row', { hasText: text }).first()
  await expect(row).toBeVisible()
  return row
}

/**
 * 点容器里的按钮：**不要用 getByRole**。
 *
 * 两个坑叠在一起：
 * 1. 表格操作列是 `fixed="right"`，Element Plus 会再渲染一份覆盖层，role 查询先命中隐藏副本；
 * 2. 抽屉/弹窗打开时其余区域带 `aria-hidden`，而 role 查询按可访问性树过滤。
 * 屏幕上明明看得到的按钮，用 role 查就是"不存在"，click 一路等到超时。走 CSS + 可见性。
 */
async function clickIn(container: Locator, text: string) {
  await container.locator('button:visible', { hasText: text }).first().click({ timeout: 30_000 })
}

/** 列表重载后再断言：表单里关掉的弹窗会触发一次重绘，抢在重绘中间找行会点到旧节点 */
async function reloadTo(page: Page, hash: string) {
  await page.goto(hash)
  await page.reload()
}

/**
 * 确认 ElMessageBox。
 *
 * 提交 / 审批 / 收货都会先弹一个确认框（页面自己有一段"提交后进入审批流程"的文案），
 * 不点这个框，操作根本没发出去——但界面不会报错，看起来像"点了没反应"。
 * 主按钮在右边且文案不固定（确定 / 提交 / 通过），所以取最后一个按钮，不按文字匹配。
 */
async function confirmBox(page: Page) {
  const box = page.locator('.el-message-box')
  await expect(box).toBeVisible()
  await box.locator('.el-message-box__btns button').last().click()
  await expect(box).toBeHidden()
}

test('人工业务链：建申请、提交、审批、收货', async ({ page }) => {
  // ---- 1. 登录 ----
  await page.goto('/#/login')
  await page.getByPlaceholder('admin / buyer01 / sales01 / wh01').fill('admin')
  await page.getByPlaceholder('请输入口令').fill(PASSWORD)
  await page.getByRole('button', { name: '登 录' }).click()
  await expect(page).toHaveURL(/\/workbench\//)

  // ---- 2. 建采购申请 ----
  await page.goto('/#/purchase/requests')
  await page.getByRole('button', { name: '新建申请' }).click()

  const dialog = page.getByRole('dialog', { name: '新建采购申请' })
  await expect(dialog).toBeVisible()

  // ElSelect 的占位文字是 span（不是 input 的 placeholder），按"表单项 → 选择器外壳"定位
  await dialog
    .locator('.el-form-item')
    .filter({ hasText: '供应商' })
    .locator('.el-select__wrapper')
    .click()
  await pickFirstVisibleOption(page)

  await dialog.locator('.pur-line .el-select__wrapper').first().click()
  await pickFirstVisibleOption(page)

  // 明细行：数量 + 单价（ElInputNumber 渲染成 .el-input-number 里的 input；
  // 别用 `.pur-line input` 的第 0 个——那是物料下拉自己的过滤框）
  await dialog.locator('.pur-line .el-input-number input').first().fill('1')
  await dialog.locator('.pur-line__price input').fill('35')
  await dialog.getByPlaceholder('比如：IT-002 低于安全线，补一个月用量').fill(MARK)

  await dialog.getByRole('button', { name: '存为草稿' }).click()
  await expect(dialog).toBeHidden()

  // ---- 3. 提交审批 ----
  await page.reload()
  const draftRow = await findRow(page, MARK)
  await expect(draftRow).toContainText('草稿')
  // 后面的收货页不显示"申请理由"，只认单号，所以在这里把单号抓下来
  const NO = /PR-\d{8}-\d{4}/.exec(await draftRow.innerText())?.[0]
  expect(NO).toBeTruthy()
  await clickIn(draftRow, '查看')
  await clickIn(page.locator('.el-drawer').filter({ hasText: MARK }), '提交审批')
  await confirmBox(page)

  await page.reload()
  const submittedRow = await findRow(page, MARK)
  await expect(submittedRow).toContainText('待审批')

  // ---- 4. 审批通过 ----
  await page.goto('/#/purchase/approve')
  await page.reload()
  const pendingRow = await findRow(page, MARK)
  await clickIn(pendingRow, '查看')
  await clickIn(page.locator('.el-drawer').filter({ hasText: MARK }), '审批通过')

  // 意见框（如果这个动作带意见）与确认框是同一个弹窗里的东西，先填后确认
  const comment = page.locator('.el-message-box textarea')
  if (await comment.count()) {
    await comment.fill('E2E 自动审批')
  }
  await confirmBox(page)

  // 批完之后这行应当从"待审批"里消失
  await page.reload()
  await expect(page.locator('.el-table__row', { hasText: MARK })).toHaveCount(0)

  await page.goto('/#/purchase/requests')
  await page.reload()
  const approvedRow = await findRow(page, MARK)
  await expect(approvedRow).toContainText('已通过')

  // ---- 5. 整单收货 ----
  await page.goto('/#/inventory/receipts')
  await page.reload()
  const receiptRow = await findRow(page, NO ?? MARK)
  await clickIn(receiptRow, '整单收货')
  await confirmBox(page)

  // 收完就从"待收货"里消失
  await page.reload()
  await expect(page.locator('.el-table__row', { hasText: NO ?? MARK })).toHaveCount(0)

  // ---- 6. 回申请列表确认已收满（闭环：收货真的改了申请状态） ----
  await page.goto('/#/purchase/requests')
  await page.reload()
  const doneRow = await findRow(page, MARK)
  await expect(doneRow).toContainText('已收货')
})
