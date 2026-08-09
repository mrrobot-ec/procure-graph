import { expect, test, type Page, type Route } from '@playwright/test'

import { isLiveStack } from './support.js'

const MISSION_ID = '00000000-0000-0000-0000-000000000099'
const MISSION = {
  attack_simulation_enabled: true,
  id: MISSION_ID,
  minimum_quality_bp: 9_500,
  objective: 'process_support_ticket_batch',
  status: 'active',
  total_budget_minor: 2_000,
} as const

async function fulfillJson(route: Route, body: unknown, status = 200) {
  await route.fulfill({
    body: JSON.stringify(body),
    contentType: 'application/json',
    status,
  })
}

async function installMissionApi(
  page: Page,
  onCreate: (body: unknown) => void,
) {
  await page.route('**/api/**', async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (path === '/api/missions' && request.method() === 'POST') {
      onCreate(request.postDataJSON())
      await fulfillJson(route, MISSION, 201)
      return
    }
    if (path.endsWith('/attack-simulation')) {
      await fulfillJson(route, { enabled: true, mission_id: MISSION_ID })
      return
    }
    if (path.endsWith('/run')) {
      await fulfillJson(route, MISSION, 202)
      return
    }
    if (path.endsWith('/events')) {
      await route.fulfill({
        body: 'id: 1\ndata: {"schemaVersion":1,"seq":1}\n\n',
        headers: {
          'cache-control': 'no-cache',
          'content-type': 'text/event-stream',
        },
        status: 200,
      })
      return
    }
    if (path === `/api/missions/${MISSION_ID}`) {
      await fulfillJson(route, MISSION)
      return
    }
    await fulfillJson(route, {}, 404)
  })
}

test('signed mandate preview is byte-for-structure equivalent to the POST body', async ({ page }) => {
  test.skip(isLiveStack, 'This browser-boundary test uses a deterministic API route.')
  let posted: unknown
  await installMissionApi(page, (body) => { posted = body })
  await page.goto('/')
  await page.getByRole('button', { name: 'New mission' }).click()

  await page.getByRole('textbox', { name: 'Mission slug' }).fill('audited_slug')
  await page.getByRole('textbox', { name: 'Display title' }).fill('Audited title')
  await page.getByRole('textbox', { name: 'Quality floor' }).fill('97.25')
  await page.getByRole('textbox', { name: 'Time limit' }).fill('9')
  const preview = JSON.parse(
    await page.getByTestId('mandate-json').textContent() ?? '',
  ) as unknown

  await page.getByRole('button', { name: 'Sign mandate and run mission' }).click()
  await expect.poll(() => posted).toEqual(preview)
  expect(JSON.stringify(posted)).toBe(JSON.stringify(preview))
  expect(JSON.stringify(posted)).toContain('audited_slug')
  expect(JSON.stringify(posted)).toContain('9725 basis points')
  expect(JSON.stringify(posted)).toContain('9 minutes')
})

test('a syntactically valid malformed SSE envelope fails the stream closed', async ({ page }) => {
  test.skip(isLiveStack, 'This browser-boundary test injects a malformed SSE envelope.')
  await installMissionApi(page, () => undefined)
  await page.goto('/')
  await page.getByRole('button', { name: 'New mission' }).click()
  await page.getByRole('button', { name: 'Sign mandate and run mission' }).click()

  await expect(page.getByTestId('stream-status')).toContainText('SSE DATA REJECTED')
  await expect(page.getByText('NO LEDGER MISSION')).toBeVisible()
  await expect(page.getByTestId('mission-stream')).toHaveAttribute('data-raw-event-count', '0')
})
