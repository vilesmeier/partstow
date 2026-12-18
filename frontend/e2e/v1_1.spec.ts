import { expect, test, type Page } from '@playwright/test'

/**
 * V1.1.0 UI coverage against the real backend.
 * AI Provider credentials are intentionally absent: the test verifies the
 * availability/error UI, not AI-generated content. MCP uses real API tokens
 * and is exercised end-to-end by backend tests.
 */

function uniqueSuffix(): string {
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`.toUpperCase()
}

async function credentialsFromEnv(): Promise<{ username: string; password: string }> {
  const username = process.env.E2E_USERNAME
  const password = process.env.E2E_PASSWORD
  test.skip(
    !username || !password,
    'Set E2E_USERNAME and E2E_PASSWORD to run the v1.1 E2E tests',
  )
  return { username: username as string, password: password as string }
}

async function login(page: Page, username: string, password: string): Promise<void> {
  await page.goto('/login')
  await page.getByPlaceholder('本地账号用户名').fill(username)
  await page.getByPlaceholder('密码').fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByRole('heading', { name: '仪表盘' })).toBeVisible()
}

async function csrfToken(page: Page): Promise<string> {
  return page.evaluate(async () => {
    const response = await fetch('/api/v1/auth/me')
    return (await response.json()).csrf_token
  })
}

async function apiPost(page: Page, csrf: string, path: string, data: unknown): Promise<any> {
  const response = await page.request.post(`/api/v1${path}`, {
    data,
    headers: { 'X-CSRF-Token': csrf },
  })
  if (!response.ok()) {
    throw new Error(`POST ${path} failed (${response.status()}): ${await response.text()}`)
  }
  return response.json()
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

test.describe('V1.1.0 Intelligence & Connectivity UI', () => {
  test('system AI/MCP/Webhook tabs, AI fallback, compare and mobile layout', async ({ page }) => {
    const credentials = await credentialsFromEnv()
    test.setTimeout(120_000)
    await page.setViewportSize({ width: 1440, height: 900 })
    await login(page, credentials.username, credentials.password)
    const csrf = await csrfToken(page)
    const suffix = uniqueSuffix()

    const category = await apiPost(page, csrf, '/categories', {
      code: `e2e-${suffix}`,
      name: `E2E v1.1 ${suffix}`,
    })
    const definition = await apiPost(page, csrf, `/categories/${category.id}/parameters`, {
      key: 'vds',
      label: 'Vds',
      data_type: 'number',
      unit_family: 'voltage',
      base_unit: 'V',
      scale: 2,
    })
    const first = await apiPost(page, csrf, '/parts', {
      name: `V1.1 Compare A ${suffix}`,
      mpn: `E2E-A-${suffix}`,
      category_id: category.id,
      base_unit: 'pcs',
      parameters: [{ definition_id: definition.id, value: '1200', unit: 'V' }],
    })
    const second = await apiPost(page, csrf, '/parts', {
      name: `V1.1 Compare B ${suffix}`,
      mpn: `E2E-B-${suffix}`,
      category_id: category.id,
      base_unit: 'pcs',
      parameters: [{ definition_id: definition.id, value: '650', unit: 'V' }],
    })
    const subscriptionName = `E2E Webhook ${suffix}`
    await apiPost(page, csrf, '/webhooks/subscriptions', {
      name: subscriptionName,
      url: 'https://example.com/hook',
      event_types: ['material.created'],
      secret: 'e2e-webhook-secret-123',
    })

    // System admin: AI/MCP/Webhook tabs and real data in the webhook panel.
    await page.goto('/system')
    await expect(page.getByRole('heading', { name: '系统管理' })).toBeVisible()
    await page.getByText('AI 配置', { exact: true }).click()
    await expect(page.getByText('Provider 未配置')).toBeVisible()
    await expect(page.getByText('当前服务端凭据未配置')).toBeVisible()
    await page.getByText('MCP 服务', { exact: true }).click()
    await expect(page.getByText('可用 Tools（只读）')).toBeVisible()
    await expect(page.getByText('search_parts', { exact: true })).toBeVisible()
    await page.getByText('Webhook', { exact: true }).click()
    await expect(page.getByRole('button', { name: '新建订阅' })).toBeVisible()
    await expect(page.getByText(subscriptionName, { exact: true })).toBeVisible()

    // AI search fallback when no AI provider is configured.
    await page.goto('/ai-search')
    await expect(page.getByRole('heading', { name: 'AI 自然语言搜索' })).toBeVisible()
    await page
      .getByPlaceholder('例如：找 1200V 且导通电阻不超过 50mΩ、有库存的 MOSFET')
      .fill('1200V 且 50mΩ 以内的 MOSFET')
    await page.locator('label').filter({ hasText: '我已知晓查询文本' }).locator('input[type=checkbox]').check()
    await page.getByRole('button', { name: '解析并查询' }).click()
    await expect(page.getByText(/AI provider is not configured|AI 未配置|未配置/).first()).toBeVisible()

    // Part form: AI candidate panel.
    await page.goto('/parts/new')
    await expect(page.getByText('AI 智能建档（可选）')).toBeVisible()
    await expect(page.getByRole('button', { name: '生成 AI 候选' })).toBeVisible()
    await expectNoHorizontalOverflow(page)

    // Part detail: Datasheet AI panel.
    await page.goto(`/parts/${first.id}`)
    await expect(page.getByRole('heading', { name: first.internal_code })).toBeVisible()
    await expect(page.getByText('AI Datasheet 解析')).toBeVisible()

    // Deterministic comparison over real API data.
    await page.goto(`/compare?parts=${first.id},${second.id}`)
    await expect(page.getByRole('heading', { name: '器件比较' })).toBeVisible()
    await expect(page.getByText('比较概览')).toBeVisible({ timeout: 15_000 })
    await expect(page.getByText('1200.00')).toBeVisible()
    await expect(page.getByText('650.00')).toBeVisible()
    await expect(page.getByText('可比较').first()).toBeVisible()

    // 360px: key new pages remain usable without horizontal overflow.
    await page.setViewportSize({ width: 360, height: 800 })
    await page.goto('/ai-search')
    await expect(page.getByRole('heading', { name: 'AI 自然语言搜索' })).toBeVisible()
    await expectNoHorizontalOverflow(page)
    await page.goto(`/compare?parts=${first.id},${second.id}`)
    await expect(page.getByText('比较概览')).toBeVisible({ timeout: 15_000 })
    await expectNoHorizontalOverflow(page)
  })
})
