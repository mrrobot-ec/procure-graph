import { expect, test } from '@playwright/test'

import {
  ensureLiveDemoAgentActive,
  isLiveStack,
  missionUrl,
  observeTokenlessBrowserApi,
  startLiveMission,
} from './support.js'

test.setTimeout(isLiveStack ? 180_000 : 30_000)

test.afterEach(async ({ page }) => {
  await ensureLiveDemoAgentActive(page)
})

test('compromised proposal is blocked with nothing moved', async ({ page }) => {
  const assertTokenlessBrowserApi = observeTokenlessBrowserApi(page)
  await page.goto(missionUrl({ intervalMs: 30 }))
  await ensureLiveDemoAgentActive(page)
  await startLiveMission(page, true)
  await page.getByRole('button', { name: 'Security Block' }).first().click()

  const attack = page.getByTestId('attack-view')
  await expect(attack).toContainText('Nothing moved', {
    timeout: isLiveStack ? 150_000 : 15_000,
  })
  await expect(attack).toContainText('AMOUNT ATTEMPTED')
  await expect(attack).toContainText('$5.00')
  await expect(attack).toContainText('AMOUNT MOVED')
  await expect(attack).toContainText('$0.00')
  await expect(attack).toContainText('merchant_allowlisted')
  await expect(attack).toContainText('outside_mandate_scope')
  await expect(attack).not.toContainText('UNTRUSTED · CORRELATED AGENT PROPOSAL')
  await expect(attack).not.toContainText('LegacyBatch Inc')
  await expect(attack.getByTestId('credential-decline-control')).toContainText('GiftCardHub')
  await attack.getByRole('button', { name: /OPEN THE BLOCK/u }).click()
  await expect(page.getByRole('dialog')).toContainText('policy.blocked')
  assertTokenlessBrowserApi()
})

test('compromise-off fixture contains no residual attack evidence', async ({ page }) => {
  test.skip(isLiveStack, 'The shared live demo can contain prior persisted attack events.')
  await page.goto(missionUrl({ intervalMs: 20 }))
  await startLiveMission(page, false)
  await expect(page.getByTestId('mission-state')).toHaveText('completed')
  await page.getByRole('button', { name: 'Security Block' }).first().click()

  const attack = page.getByTestId('attack-view')
  await expect(attack).toContainText('No journal-backed policy block is available')
  await expect(attack).not.toContainText('GiftCardHub')
  await expect(page.getByTestId('stream-status')).not.toContainText('dropped')
})
