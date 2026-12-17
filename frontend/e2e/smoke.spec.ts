import { expect, test } from '@playwright/test'

/**
 * Minimal smoke coverage. These tests exercise the real backend through the
 * same-origin /api proxy. Set E2E_USERNAME / E2E_PASSWORD to run the login test
 * against an existing local account (the test never creates data by itself).
 */
test.describe('PartStow smoke', () => {
  test('unauthenticated visitors are redirected to the login form', async ({ page }) => {
    await page.goto('/')
    await expect(page).toHaveURL(/\/login/)
    await expect(page.getByPlaceholder('本地账号用户名')).toBeVisible()
    await expect(page.getByPlaceholder('密码')).toBeVisible()
    await expect(page.getByRole('button', { name: '登录', exact: true })).toBeVisible()
  })

  test('OIDC callback error is shown on the login page', async ({ page }) => {
    await page.goto('/login?oidc_error=oidc_authorization_denied')
    await expect(page.getByText('OIDC 登录未完成')).toBeVisible()
    await expect(page.getByText('身份提供方拒绝了本次登录请求')).toBeVisible()
  })

  test('OIDC account rejection messages are shown on the login page', async ({ page }) => {
    await page.goto('/login?oidc_error=oidc_unmapped_user')
    await expect(page.getByText('该 OIDC 账号未配置角色映射，请联系管理员')).toBeVisible()
    await page.goto('/login?oidc_error=oidc_user_disabled')
    await expect(page.getByText('该账号已被禁用，请联系管理员')).toBeVisible()
  })

  test('local login reaches the dashboard', async ({ page }) => {
    const username = process.env.E2E_USERNAME
    const password = process.env.E2E_PASSWORD
    test.skip(
      !username || !password,
      'Set E2E_USERNAME and E2E_PASSWORD to run the authenticated smoke test',
    )
    await page.goto('/login')
    await page.getByPlaceholder('本地账号用户名').fill(username as string)
    await page.getByPlaceholder('密码').fill(password as string)
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await expect(page).toHaveURL(/\/$/)
    await expect(page.getByRole('heading', { name: '仪表盘' })).toBeVisible()
    await expect(page.getByText('按计量单位汇总库存')).toBeVisible()
  })
})
