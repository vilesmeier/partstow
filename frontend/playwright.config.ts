import { defineConfig, devices } from '@playwright/test'

/**
 * E2E configuration.
 *
 * The specs expect a real PartStow backend + frontend origin (no mocks). Start
 * the backend with a test data directory and run `npm run dev` (Vite proxies
 * /api to 127.0.0.1:8000), or point PLAYWRIGHT_BASE_URL at a deployed instance.
 * There is intentionally no `webServer` block here so credentials and database
 * setup stay explicit and are never baked into the repository.
 */
const baseURL = process.env.PLAYWRIGHT_BASE_URL ?? 'http://127.0.0.1:5173'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  // The E2E specs share one real backend/database; run serially like the
  // verified local/CI workflow.
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  timeout: 30_000,
  expect: { timeout: 5_000 },
  reporter: 'list',
  use: {
    baseURL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
})
