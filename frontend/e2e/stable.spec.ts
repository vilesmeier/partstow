import { expect, test, type Page } from '@playwright/test'

/**
 * V1.0.0 Stable E2E coverage against the real backend (no mocks).
 *
 * Required environment: PLAYWRIGHT_BASE_URL, E2E_USERNAME, E2E_PASSWORD.
 * External supplier credentials are not required: the tests verify the
 * configured/unconfigured fallback UI and the manual creation path, while
 * provider contract behavior is covered by backend tests.
 */

interface Credentials {
  username: string
  password: string
}

function uniqueSuffix(): string {
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`.toUpperCase()
}

async function login(page: Page, credentials: Credentials): Promise<any> {
  await page.goto('/login')
  await page.getByPlaceholder('本地账号用户名').fill(credentials.username)
  await page.getByPlaceholder('密码').fill(credentials.password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByRole('heading', { name: '仪表盘' })).toBeVisible()
  return page.evaluate(async () => {
    const response = await fetch('/api/v1/auth/me')
    return response.json()
  })
}

async function apiPost(
  page: Page,
  csrf: string,
  path: string,
  data: unknown,
): Promise<any> {
  const response = await page.request.post(`/api/v1${path}`, {
    data,
    headers: { 'X-CSRF-Token': csrf },
  })
  if (!response.ok()) {
    throw new Error(`POST ${path} failed (${response.status()}): ${await response.text()}`)
  }
  return response.json()
}

async function clickDialogButton(page: Page, name: string): Promise<void> {
  const button = page.locator('.n-dialog').getByRole('button', { name, exact: true }).last()
  await expect(button).toBeVisible()
  await button.click()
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

async function credentialsFromEnv(): Promise<Credentials> {
  const username = process.env.E2E_USERNAME
  const password = process.env.E2E_PASSWORD
  test.skip(
    !username || !password,
    'Set E2E_USERNAME and E2E_PASSWORD to run the stable E2E tests',
  )
  return { username: username as string, password: password as string }
}

test.describe('V1.0.0 Stable', () => {
  test('API token creation, one-time display, bearer use and revocation', async ({ page }) => {
    const credentials = await credentialsFromEnv()
    test.setTimeout(90_000)
    await page.setViewportSize({ width: 1440, height: 900 })
    await login(page, credentials)
    const me = await page.evaluate(async () => {
      const response = await fetch('/api/v1/auth/me')
      return response.json()
    })

    await page.goto('/tokens')
    await expect(page.getByRole('heading', { name: 'API 令牌' })).toBeVisible()
    await expectNoHorizontalOverflow(page)

    const name = `e2e-token-${uniqueSuffix()}`
    await page.locator('#token-name').fill(name)
    await page.getByRole('button', { name: '选择只读' }).click()
    await page.getByRole('button', { name: '创建令牌' }).click()

    const modal = page.locator('.n-modal').filter({ hasText: '请立即保存 API 令牌' })
    await expect(modal).toBeVisible()
    const tokenText = await modal.locator('.ps-pre').first().innerText()
    const token = tokenText.trim()
    expect(token.startsWith('pst_')).toBe(true)
    expect(token.length).toBeGreaterThan(40)
    await expect(modal.getByText('它只会在创建时显示一次')).toBeVisible()
    await modal.getByRole('button', { name: '我已保存，关闭' }).click()
    await expect(modal).not.toBeVisible()

    await expect(page.getByRole('cell', { name, exact: true })).toBeVisible()
    await expect(page.getByText(token, { exact: true })).toHaveCount(0)

    const withToken = await page.request.get('/api/v1/parts', {
      headers: { Authorization: `Bearer ${token}` },
    })
    expect(withToken.status()).toBe(200)
    const deniedWrite = await page.request.post('/api/v1/categories', {
      headers: { Authorization: `Bearer ${token}` },
      data: { code: `TOKEN-${uniqueSuffix()}`, name: 'Token should be read-only' },
    })
    expect(deniedWrite.status()).toBe(403)
    expect((await deniedWrite.json()).code).toBe('insufficient_scope')
    const deniedAdmin = await page.request.get('/api/v1/settings', {
      headers: { Authorization: `Bearer ${token}` },
    })
    expect(deniedAdmin.status()).toBe(403)

    const row = page.locator('tbody tr').filter({ hasText: name }).first()
    await row.getByRole('button', { name: '撤销' }).click()
    await clickDialogButton(page, '撤销')
    await expect(row.getByText('已撤销')).toBeVisible()
    const revoked = await page.request.get('/api/v1/parts', {
      headers: { Authorization: `Bearer ${token}` },
    })
    expect(revoked.status()).toBe(401)

    // Audit log records token create/revoke without leaking the raw secret.
    const audit = await page.evaluate(async () => {
      const response = await fetch('/api/v1/audit-logs?action=api_token.revoke&page_size=100')
      return { status: response.status, body: await response.text() }
    })
    expect(audit.status).toBe(200)
    expect(audit.body).not.toContain(token)
    expect(me.user?.permissions?.includes('system.admin')).toBe(true)
    void me
  })

  test('external provider fallback shows clear status and manual part creation still works', async ({
    page,
  }) => {
    const credentials = await credentialsFromEnv()
    test.setTimeout(90_000)
    await page.setViewportSize({ width: 1440, height: 900 })
    const me = await login(page, credentials)
    const suffix = uniqueSuffix()
    const category = await apiPost(page, me.csrf_token, '/categories', {
      code: `E2E-UI-${suffix}`,
      name: `E2E UI Category ${suffix}`,
    })

    await page.goto('/parts/new')
    await expect(page.getByRole('heading', { name: '新建物料' })).toBeVisible()
    await page.getByRole('button', { name: '查询外部候选' }).click()
    const searchModal = page.locator('.n-modal').filter({ hasText: '查询外部物料候选' })
    await expect(searchModal).toBeVisible()
    await expect(
      searchModal.getByText(/没有可用的外部物料 Provider|尚未配置服务端凭据/).first(),
    ).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(searchModal).not.toBeVisible()

    const name = `Manual E2E part ${suffix}`
    await page.locator('#part-name').fill(name)
    const categoryField = page.locator('.ps-field').filter({ hasText: '分类（必填）' }).first()
    await categoryField.locator('.n-base-selection').click()
    await page
      .locator('.n-tree-select-menu')
      .locator('.n-tree-node')
      .filter({ hasText: category.name })
      .first()
      .click()
    await page.locator('#part-unit').fill('pcs')
    await page.getByRole('button', { name: '创建物料' }).click()
    await expect(page).toHaveURL(/\/parts\/[0-9a-f-]{36}$/)
    await expect(page.getByRole('heading', { name: /P-\d+/ }).first()).toBeVisible()
    await expect(page.getByText(name).first()).toBeVisible()
    await expect(page.getByText('尚未应用外部供应商数据').first()).toBeVisible()
  })

  test('system administration shows external provider status and connection test result', async ({
    page,
  }) => {
    const credentials = await credentialsFromEnv()
    test.setTimeout(90_000)
    await page.setViewportSize({ width: 1440, height: 900 })
    await login(page, credentials)
    await page.goto('/system')
    await expect(page.getByRole('heading', { name: '系统管理' })).toBeVisible()
    await page.locator('.n-tabs-tab').filter({ hasText: '外部 API' }).click()
    await expect(page.getByText('DigiKey').first()).toBeVisible()
    await expect(page.getByText(/未配置凭据|可用|已禁用/).first()).toBeVisible()
    await page.getByRole('button', { name: '连接测试' }).first().click()
    await expect(page.getByText(/连接测试：服务端尚未配置该 Provider 的凭据|连接测试：连接成功/).first()).toBeVisible()
    await expect(page.locator('.n-alert').filter({ hasText: 'test-client-secret' })).toHaveCount(0)
  })

  test('360px mobile: API tokens page and external search modal remain operable', async ({
    page,
  }) => {
    const credentials = await credentialsFromEnv()
    test.setTimeout(90_000)
    await page.setViewportSize({ width: 360, height: 800 })
    await login(page, credentials)
    await page.goto('/tokens')
    await expect(page.getByRole('heading', { name: 'API 令牌' })).toBeVisible()
    await expect(page.getByRole('button', { name: '创建令牌' })).toBeVisible()
    await expectNoHorizontalOverflow(page)

    await page.goto('/parts/new')
    await expect(page.getByRole('heading', { name: '新建物料' })).toBeVisible()
    await expectNoHorizontalOverflow(page)
    await page.getByRole('button', { name: '查询外部候选' }).click()
    await expect(page.locator('.n-modal').filter({ hasText: '查询外部物料候选' })).toBeVisible()
    await expectNoHorizontalOverflow(page)
  })
})
