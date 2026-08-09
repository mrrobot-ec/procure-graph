import { expect, test } from '@playwright/test'

import {
  ensureLiveDemoAgentActive,
  isLiveStack,
  missionUrl,
  observeTokenlessBrowserApi,
  startLiveMission,
} from './support.js'

test('mission streams from signed mandate to tournament and reconciliation', async ({ page }) => {
  test.setTimeout(isLiveStack ? 180_000 : 30_000)
  const assertTokenlessBrowserApi = observeTokenlessBrowserApi(page)
  await page.goto(missionUrl({ intervalMs: 35 }))
  await ensureLiveDemoAgentActive(page)
  await startLiveMission(page, false)

  const stream = page.getByTestId('mission-stream')
  await expect(stream).toHaveAttribute('data-last-event-id', /^[1-9]\d*$/u, {
    timeout: isLiveStack ? 150_000 : 15_000,
  })
  await expect(page.getByTestId('mission-state')).toHaveText('completed', {
    timeout: isLiveStack ? 150_000 : 15_000,
  })

  await page.getByRole('button', { name: 'Provider Tournament' }).first().click()
  const tournament = page.getByTestId('tournament-view')
  await expect(tournament).toContainText('SELECTED')
  await expect(tournament).toContainText('VALID')
  await expect(tournament).toContainText('REJECTED')
  await expect(tournament).toContainText('96.00%')
  await expect(page.getByTestId('difference-vs-next-valid-offer')).toContainText('$6.00')

  await page.getByRole('button', { name: 'Reconciliation' }).first().click()
  const recon = page.getByTestId('recon-view')
  await expect(recon).toContainText('96.40%')
  await expect(recon).toContainText('$12.07')
  await expect(recon).toContainText('$7.93 remaining')
  await recon.getByRole('button').first().click()
  const drawer = page.getByRole('dialog')
  await expect(drawer).toContainText('payment.settled')
  await expect(drawer).toContainText('EVENT HASH')
  await expect(drawer).not.toContainText('HASH CHAIN')
  const explorer = drawer.getByRole('link')
  await expect(explorer).toHaveAttribute('href', /^https:\/\//u)
  await expect(drawer.getByRole('button', { name: 'CLOSE' })).toBeFocused()
  await page.keyboard.press('Shift+Tab')
  await expect(explorer).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(drawer.getByRole('button', { name: 'CLOSE' })).toBeFocused()
  await expect(page.locator('.app-background')).toHaveAttribute('aria-hidden', 'true')
  assertTokenlessBrowserApi()
})
