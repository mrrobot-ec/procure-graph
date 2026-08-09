import { expect, test } from '@playwright/test'

import {
  ensureLiveDemoAgentActive,
  isLiveStack,
  missionUrl,
  observeTokenlessBrowserApi,
  startLiveMission,
} from './support.js'

test('timeline renders incrementally and reconnect resumes without duplicates', async ({ page }) => {
  test.setTimeout(isLiveStack ? 180_000 : 30_000)
  const assertTokenlessBrowserApi = observeTokenlessBrowserApi(page)
  await page.goto(missionUrl({
    intervalMs: 60,
    reconnectAfterSeq: 12,
    reconnectDelayMs: 400,
  }))
  await ensureLiveDemoAgentActive(page)
  await startLiveMission(page, false)

  const stream = page.getByTestId('mission-stream')
  await expect.poll(async () => Number(await stream.getAttribute('data-raw-event-count'))).toBeGreaterThan(0)
  const incremental = Number(await stream.getAttribute('data-raw-event-count'))
  expect(incremental).toBeLessThan(32)

  if (!isLiveStack) {
    await expect(page.getByTestId('timeline-event-12')).toBeVisible()
    await expect(page.getByTestId('stream-status')).toContainText('SSE INTERRUPTED')
    await expect(page.getByTestId('timeline-event-14')).toBeHidden()
    await expect(page.getByTestId('stream-status')).toContainText('SSE STREAMING')
    await expect(page.getByTestId('timeline-event-14')).toBeVisible()
  }

  await expect(page.getByTestId('mission-state')).toHaveText('completed', {
    timeout: isLiveStack ? 150_000 : 15_000,
  })
  await expect(stream).toHaveAttribute('data-raw-event-count', isLiveStack ? /^[1-9]\d*$/u : '32')
  await expect(stream).toHaveAttribute('data-last-event-id', isLiveStack ? /^[1-9]\d*$/u : '37')
  assertTokenlessBrowserApi()
})
