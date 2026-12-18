import { randomUUID } from 'node:crypto'

import { expect, test, type Locator, type Page } from '@playwright/test'

/**
 * V0.2.0 Workflow E2E coverage against a real backend (no mocks).
 *
 * Required environment:
 *   PLAYWRIGHT_BASE_URL  defaults to http://127.0.0.1:5173 (Vite proxies /api to :8000)
 *   E2E_USERNAME / E2E_PASSWORD  an Admin or Editor account with
 *     material.edit, inventory.write, bom.write and purchase.write
 *   PLAYWRIGHT_BROWSERS_PATH  (in this workspace: /tmp/partstow-playwright)
 *
 * Fixtures (category, material, supplier, normal/quarantine locations and an
 * opening stock receipt) are created through the real API; the key workflow
 * steps are exercised through the real UI. Each run uses unique codes so it can
 * be repeated against the same database.
 */

const REQUIRED_PERMISSIONS = [
  'material.edit',
  'inventory.write',
  'bom.write',
  'purchase.write',
]

interface Credentials {
  username: string
  password: string
}

interface Fixtures {
  suffix: string
  partId: string
  partCode: string
  supplierName: string
  normalLocationId: string
  normalLocationCode: string
  quarantineLocationId: string
  quarantineLocationCode: string
  initialLot: string
  projectCode: string
  projectName: string
  bomCode: string
  bomName: string
  versionName: string
  orderNo: string
}

function uniqueSuffix(): string {
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`.toUpperCase()
}

async function apiGet(page: Page, path: string): Promise<any> {
  const response = await page.request.get(`/api/v1${path}`)
  if (!response.ok()) {
    throw new Error(`GET ${path} failed (${response.status()}): ${await response.text()}`)
  }
  return response.json()
}

async function apiPost(
  page: Page,
  csrf: string,
  path: string,
  data: unknown,
  extraHeaders: Record<string, string> = {},
): Promise<any> {
  const response = await page.request.post(`/api/v1${path}`, {
    data,
    headers: { 'X-CSRF-Token': csrf, ...extraHeaders },
  })
  if (!response.ok()) {
    throw new Error(`POST ${path} failed (${response.status()}): ${await response.text()}`)
  }
  return response.json()
}

async function login(page: Page, credentials: Credentials): Promise<any> {
  await page.goto('/login')
  await page.getByPlaceholder('本地账号用户名').fill(credentials.username)
  await page.getByPlaceholder('密码').fill(credentials.password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByRole('heading', { name: '仪表盘' })).toBeVisible()
  return apiGet(page, '/auth/me')
}

async function setupFixtures(page: Page, csrf: string, suffix: string): Promise<Fixtures> {
  const categories = await apiGet(page, '/categories')
  let categoryId: string | null = categories.find((category: any) => category.status === 'active')?.id ?? null
  if (!categoryId) {
    const category = await apiPost(page, csrf, '/categories', {
      code: `E2E-${suffix}`,
      name: `E2E Category ${suffix}`,
    })
    categoryId = category.id
  }
  const partCode = `P-${suffix}`
  const part = await apiPost(page, csrf, '/parts', {
    internal_code: partCode,
    name: `E2E Part ${suffix}`,
    category_id: categoryId,
    base_unit: 'pcs',
    quantity_scale: 0,
  })
  const supplierName = `E2E Supplier ${suffix}`
  await apiPost(page, csrf, '/suppliers', { name: supplierName })
  const normalLocation = await apiPost(page, csrf, '/locations', {
    code: `N-${suffix}`,
    name: `E2E Normal ${suffix}`,
    availability: 'normal',
  })
  const quarantineLocation = await apiPost(page, csrf, '/locations', {
    code: `Q-${suffix}`,
    name: `E2E Quarantine ${suffix}`,
    availability: 'quarantine',
  })
  const initialLot = `INIT-${suffix}`
  await apiPost(
    page,
    csrf,
    '/inventory/receive',
    {
      part_id: part.id,
      location_id: normalLocation.id,
      lot_code: initialLot,
      quantity: '4',
      source: 'E2E opening stock',
      reason: 'E2E setup',
    },
    { 'Idempotency-Key': randomUUID() },
  )
  return {
    suffix,
    partId: part.id,
    partCode,
    supplierName,
    normalLocationId: normalLocation.id,
    normalLocationCode: normalLocation.code,
    quarantineLocationId: quarantineLocation.id,
    quarantineLocationCode: quarantineLocation.code,
    initialLot,
    projectCode: `PRJ-${suffix}`,
    projectName: `E2E Project ${suffix}`,
    bomCode: `BOM-${suffix}`,
    bomName: `E2E BOM ${suffix}`,
    versionName: `V${suffix.slice(0, 12)}`,
    orderNo: `PO-${suffix}`,
  }
}

async function chooseSelectOption(page: Page, select: Locator, text: string): Promise<void> {
  const trigger = select.locator('.n-base-selection').first()
  if ((await trigger.count()) > 0) await trigger.click()
  else await select.click()
  const option = page.locator('.n-base-select-option').filter({ hasText: text }).first()
  await expect(option).toBeVisible()
  await option.click()
}

async function clickDialogButton(page: Page, name: string): Promise<void> {
  const dialog = page.locator('.n-dialog').last()
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name, exact: true }).click()
  await expect(dialog).toBeHidden()
}

async function expectNoOpenDialog(page: Page): Promise<void> {
  await expect(page.getByRole('dialog')).toHaveCount(0)
}

async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  const sizes = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }))
  expect(
    sizes.scrollWidth,
    `horizontal overflow at ${page.url()} (${sizes.scrollWidth} > ${sizes.innerWidth})`,
  ).toBeLessThanOrEqual(sizes.innerWidth + 1)
}

async function runWorkflow(
  page: Page,
  credentials: Credentials,
  options: { mobile: boolean },
): Promise<void> {
  const me = await login(page, credentials)
  const permissions: string[] = me.user?.permissions ?? []
  test.skip(
    !REQUIRED_PERMISSIONS.every((permission) => permissions.includes(permission)),
    'The E2E account must have material.edit, inventory.write, bom.write and purchase.write',
  )
  const csrf: string = me.csrf_token

  const fixtures = await setupFixtures(page, csrf, uniqueSuffix())
  const mobile = options.mobile

  if (mobile) {
    await page.getByRole('button', { name: '打开导航' }).click()
    await page.locator('.n-drawer').getByText('项目', { exact: true }).click()
    await expect(page).toHaveURL(/\/projects$/)
  } else {
    await page.goto('/projects')
  }
  await expect(page.getByRole('heading', { name: '项目' })).toBeVisible()
  if (mobile) await expectNoHorizontalOverflow(page)

  // project -> BOM -> draft version
  await page.getByRole('button', { name: '新建项目' }).click()
  await page.getByPlaceholder('例如 PRJ-001').fill(fixtures.projectCode)
  await page.getByPlaceholder('例如 主控板 V2').fill(fixtures.projectName)
  await page.getByRole('button', { name: '创建', exact: true }).click()
  await expect(page).toHaveURL(/\/projects\/[0-9a-f-]{36}$/)
  await expectNoOpenDialog(page)
  const projectId = new URL(page.url()).pathname.split('/').pop() as string
  await expect(page.getByRole('heading', { name: new RegExp(fixtures.projectCode) })).toBeVisible()
  if (mobile) await expectNoHorizontalOverflow(page)

  await page.getByRole('button', { name: '新建 BOM' }).click()
  await page.getByPlaceholder('例如 MAIN-V1').fill(fixtures.bomCode)
  await page.getByPlaceholder('例如 主控板物料清单').fill(fixtures.bomName)
  await page.getByRole('button', { name: '创建', exact: true }).click()
  await expect(page).toHaveURL(/\/boms\/[0-9a-f-]{36}$/)
  await expectNoOpenDialog(page)
  const bomId = new URL(page.url()).pathname.split('/').pop() as string

  await page.getByRole('button', { name: '新建版本' }).click()
  await page.getByPlaceholder('例如 V1.0、REV-B').fill(fixtures.versionName)
  await page.getByRole('button', { name: '创建', exact: true }).click()
  await expect(page).toHaveURL(/\/boms\/[0-9a-f-]{36}\?version=/)
  await expectNoOpenDialog(page)
  const versionId = new URL(page.url()).searchParams.get('version') as string
  await expect(page.getByRole('button', { name: '导入 BOM 明细' })).toBeVisible()

  // BOM import with the target version preselected
  await page.getByRole('button', { name: '导入 BOM 明细' }).click()
  await expect(page).toHaveURL(/\/imports\?/)
  await expect(
    page.getByText(new RegExp(`${fixtures.versionName}（草稿`)),
  ).toBeVisible({ timeout: 15_000 })
  const csv = [
    'internal_code,designators,quantity,unit',
    `${fixtures.partCode},"C1 C2",2,pcs`,
    '',
  ].join('\n')
  await page.locator('input[type=file]').setInputFiles({
    name: 'bom-e2e.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(csv, 'utf-8'),
  })
  await page.getByRole('button', { name: '生成预览' }).click()
  await expect(page.getByRole('button', { name: '提交选中的 1 行' })).toBeVisible()
  await page.getByRole('button', { name: '提交选中的 1 行' }).click()
  await expect(page.getByText('BOM 导入已提交', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: '打开目标 BOM 版本' }).click()
  await expect(page).toHaveURL(/\/boms\/[0-9a-f-]{36}\?version=/)
  await expect(page.getByRole('link', { name: fixtures.partCode })).toBeVisible()
  if (mobile) await expectNoHorizontalOverflow(page)

  // release
  await page.getByRole('button', { name: '发布版本' }).click()
  await clickDialogButton(page, '发布')
  await expect(page.getByText('已发布', { exact: true }).first()).toBeVisible()

  // shortage -> purchase request
  await page.getByPlaceholder('计划数量').fill('5')
  await page.getByRole('button', { name: '计算缺料' }).click()
  await expect(page.getByText('已匹配物料缺口（1）')).toBeVisible()
  await page.getByRole('button', { name: '转采购申请' }).click()
  const conversion = page.getByTestId('conversion-modal')
  await expect(conversion).toBeVisible()
  await conversion.getByRole('button', { name: '确认生成 1 条采购申请' }).click()
  await expect(conversion.getByText('已创建 1 条采购申请（实时缺口（仅扣减可用库存））')).toBeVisible()
  await expect(conversion.getByRole('link', { name: /查看采购申请/ }).first()).toBeVisible()
  await conversion.getByRole('button', { name: '关闭', exact: true }).click()
  await expect(conversion).not.toBeVisible()

  // purchase request: confirm and merge into an ordered purchase order
  await page.goto('/purchase?tab=requests')
  await expect(page.getByRole('heading', { name: '采购' })).toBeVisible()
  if (mobile) await expectNoHorizontalOverflow(page)
  const requestRow = page.locator('tbody tr').filter({ hasText: fixtures.partCode }).first()
  await expect(requestRow).toBeVisible()
  await requestRow.getByRole('button', { name: '确认', exact: true }).click()
  await clickDialogButton(page, '确认')
  await expect(requestRow.getByText('已确认')).toBeVisible()
  await requestRow.locator('input.ps-checkbox').check()
  await page.getByRole('button', { name: '合并预览并下单（1）' }).click()
  const merge = page.getByTestId('merge-modal')
  await expect(merge).toBeVisible()
  await expect(merge.getByText('来源需求合计', { exact: true })).toBeVisible()
  await chooseSelectOption(page, merge.getByTestId('merge-supplier-select'), fixtures.supplierName)
  await merge.getByPlaceholder('例如 PO-2026-002').fill(fixtures.orderNo)
  await merge.getByRole('button', { name: /直接生成已下单订单（1 个物料）/ }).click()
  await expect(page).toHaveURL(/\/purchase\/orders\/[0-9a-f-]{36}$/)
  await expect(merge).not.toBeVisible()
  const orderId = new URL(page.url()).pathname.split('/').pop() as string
  await expect(page.getByText('已下单', { exact: true }).first()).toBeVisible()
  if (mobile) await expectNoHorizontalOverflow(page)

  // first (partial) receipt: 2 qualified into the normal location
  await page.locator('.ps-page-extra').getByRole('button', { name: '确认收货' }).click()
  let receipt = page.getByTestId('receipt-modal')
  await expect(receipt).toBeVisible()
  await receipt.locator('#receipt-quantity-0').fill('2')
  await receipt.locator('#receipt-lot-0').fill(`LOT-1-${fixtures.suffix}`)
  await chooseSelectOption(
    page,
    receipt.getByTestId('receipt-location-0'),
    fixtures.normalLocationCode,
  )
  await receipt.getByRole('button', { name: '确认收货', exact: true }).click()
  await expect(page.getByText('收货已确认', { exact: true })).toBeVisible()
  await expect(page.getByText('部分收货', { exact: true }).first()).toBeVisible()
  await expect(receipt).not.toBeVisible()

  // second receipt split into qualified + quarantine lines
  await page.locator('.ps-page-extra').getByRole('button', { name: '确认收货' }).click()
  receipt = page.getByTestId('receipt-modal')
  await expect(receipt).toBeVisible()
  await receipt.locator('#receipt-quantity-0').fill('3')
  await receipt.locator('#receipt-lot-0').fill(`LOT-2A-${fixtures.suffix}`)
  await chooseSelectOption(
    page,
    receipt.getByTestId('receipt-location-0'),
    fixtures.normalLocationCode,
  )
  await receipt.getByRole('button', { name: '添加收货行' }).click()
  await receipt.locator('#receipt-quantity-1').fill('1')
  await receipt.locator('#receipt-lot-1').fill(`LOT-2B-${fixtures.suffix}`)
  await chooseSelectOption(
    page,
    receipt.getByTestId('receipt-disposition-1'),
    '隔离入库',
  )
  await chooseSelectOption(
    page,
    receipt.getByTestId('receipt-location-1'),
    fixtures.quarantineLocationCode,
  )
  await receipt.getByRole('button', { name: '确认收货', exact: true }).click()
  await expect(page.getByText('已收货', { exact: true }).first()).toBeVisible()
  await expect(receipt).not.toBeVisible()

  const orderDetail = await apiGet(page, `/purchase-orders/${orderId}`)
  expect(orderDetail.state).toBe('received')
  expect(orderDetail.receipts).toHaveLength(2)
  expect(orderDetail.items[0].qty_received).toBe('6')

  // project issue with project + BOM version linkage
  const issueReason = `E2E issue ${fixtures.suffix}`
  await page.goto(`/inventory?tab=stock&part_id=${fixtures.partId}`)
  const stockRow = page.locator('tbody tr').filter({ hasText: fixtures.initialLot }).first()
  await expect(stockRow).toBeVisible()
  if (mobile) await expectNoHorizontalOverflow(page)
  await stockRow.getByRole('button', { name: '出库', exact: true }).click()
  const issue = page.getByTestId('issue-modal')
  await expect(issue).toBeVisible()
  await issue.locator('#issue-qty').fill('2')
  const projectDetailLoaded = page.waitForResponse(
    (response) =>
      response.url().includes(`/api/v1/projects/${projectId}`) &&
      response.request().method() === 'GET' &&
      response.ok(),
  )
  await chooseSelectOption(page, issue.getByTestId('issue-project-select'), fixtures.projectCode)
  await projectDetailLoaded
  await chooseSelectOption(page, issue.getByTestId('issue-bom-select'), fixtures.versionName)
  await issue.locator('#issue-reason').fill(issueReason)
  await issue.getByRole('button', { name: '确认出库' }).click()
  await expect(issue).not.toBeVisible()

  // API verification: stock, movements and history
  const partDetail = await apiGet(page, `/parts/${fixtures.partId}`)
  expect(partDetail.available_stock).toBe('7')
  expect(partDetail.physical_stock).toBe('8')
  expect(partDetail.in_transit).toBe('0')
  expect(
    partDetail.project_references.some(
      (reference: any) =>
        reference.project_id === projectId && reference.bom_version_id === versionId,
    ),
  ).toBe(true)
  expect(
    partDetail.purchase_history.some(
      (history: any) => history.order_id === orderId && history.order_state === 'received',
    ),
  ).toBe(true)
  const quarantineStock = await apiGet(
    page,
    `/stock?part_id=${fixtures.partId}&availability=quarantine&include_zero=true&page_size=50`,
  )
  expect(
    quarantineStock.items.some(
      (item: any) =>
        item.location_code === fixtures.quarantineLocationCode && item.quantity === '1',
    ),
  ).toBe(true)
  const movements = await apiGet(
    page,
    `/movements?part_id=${fixtures.partId}&type=issue&page_size=50&sort=-occurred_at`,
  )
  const issueMovement = movements.items.find((movement: any) => movement.reason === issueReason)
  expect(issueMovement).toBeTruthy()
  expect(issueMovement.project_id).toBe(projectId)
  expect(issueMovement.bom_version_id).toBe(versionId)
  expect(issueMovement.delta_qty).toBe('-2')
  expect(issueMovement.bom_code).toBe(fixtures.bomCode)

  // The issue is queryable from both part detail and project detail
  await page.goto(`/parts/${fixtures.partId}`)
  await expect(page.getByText(issueReason).first()).toBeVisible()
  if (mobile) await expectNoHorizontalOverflow(page)
  await page.goto(`/projects/${projectId}`)
  await expect(page.getByText(issueReason).first()).toBeVisible()
  if (mobile) await expectNoHorizontalOverflow(page)
}

test.describe('V0.2.0 Workflow', () => {
  test('desktop: material -> project -> BOM import/release -> shortage -> purchase -> receipts -> project issue', async ({
    page,
  }) => {
    const username = process.env.E2E_USERNAME
    const password = process.env.E2E_PASSWORD
    test.skip(
      !username || !password,
      'Set E2E_USERNAME and E2E_PASSWORD to run the workflow E2E test',
    )
    test.setTimeout(180_000)
    await page.setViewportSize({ width: 1920, height: 1080 })
    await runWorkflow(
      page,
      { username: username as string, password: password as string },
      { mobile: false },
    )
  })

  test('360px mobile critical path: same workflow with drawer navigation and overflow checks', async ({
    page,
  }) => {
    const username = process.env.E2E_USERNAME
    const password = process.env.E2E_PASSWORD
    test.skip(
      !username || !password,
      'Set E2E_USERNAME and E2E_PASSWORD to run the workflow E2E test',
    )
    test.setTimeout(240_000)
    await page.setViewportSize({ width: 360, height: 800 })
    await runWorkflow(
      page,
      { username: username as string, password: password as string },
      { mobile: true },
    )
  })
})
