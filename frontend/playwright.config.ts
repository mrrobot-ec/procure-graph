import { defineConfig, devices } from '@playwright/test'

const DEV_BASE_URL = 'http://127.0.0.1:4174'
const stackBaseUrl = process.env.STACK_BASE_URL

export default defineConfig({
  expect: { timeout: stackBaseUrl === undefined ? 10_000 : 30_000 },
  forbidOnly: Boolean(process.env.CI),
  fullyParallel: false,
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  reporter: 'list',
  retries: process.env.CI === undefined ? 0 : 1,
  testDir: './e2e',
  timeout: stackBaseUrl === undefined ? 30_000 : 120_000,
  use: {
    baseURL: stackBaseUrl ?? DEV_BASE_URL,
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
  workers: 1,
  ...(stackBaseUrl === undefined
    ? {
        webServer: {
          command: 'npm run dev -- --host 127.0.0.1 --port 4174',
          reuseExistingServer: process.env.CI === undefined,
          timeout: 120_000,
          url: DEV_BASE_URL,
        },
      }
    : {}),
})
