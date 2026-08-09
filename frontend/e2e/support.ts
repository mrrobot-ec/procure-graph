import { expect, type Page } from '@playwright/test'

export const isLiveStack = process.env.STACK_BASE_URL !== undefined
const DEMO_AGENT_ID = '00000000-0000-0000-0000-00000000d310'

interface DemoStreamSeam {
  readonly intervalMs: number
  readonly reconnectAfterSeq?: number
  readonly reconnectDelayMs?: number
}

/** Live mode uses its compose URL unchanged; dev mode opts into the demo seam. */
export function missionUrl(seam: DemoStreamSeam): string {
  if (isLiveStack) {
    return '/'
  }

  const params = new URLSearchParams({
    demoIntervalMs: seam.intervalMs.toString(),
    fixture: '1',
  })

  if (seam.reconnectAfterSeq !== undefined) {
    params.set('demoReconnectAfterSeq', seam.reconnectAfterSeq.toString())
  }

  if (seam.reconnectDelayMs !== undefined) {
    params.set('demoReconnectDelayMs', seam.reconnectDelayMs.toString())
  }

  return `/?${params.toString()}`
}

/**
 * Observe the browser-facing side of the shipped trust boundary.  Nginx adds
 * operator authentication only after these same-origin requests leave the
 * browser, so any Authorization header visible here is a credential leak.
 */
export function observeTokenlessBrowserApi(page: Page): () => void {
  if (!isLiveStack) return () => undefined

  let apiRequestCount = 0
  const browserAuthorizations: string[] = []
  const observeRequest = (request: { headers(): Record<string, string>; url(): string }) => {
    if (!new URL(request.url()).pathname.startsWith('/api/')) return

    apiRequestCount += 1
    const authorization = request.headers().authorization
    if (authorization !== undefined) browserAuthorizations.push(authorization)
  }

  page.on('request', observeRequest)
  return () => {
    page.off('request', observeRequest)
    expect(apiRequestCount).toBeGreaterThan(0)
    expect(browserAuthorizations).toEqual([])
  }
}

/**
 * Restore the fixed demo agent through a tokenless browser fetch.  A security
 * freeze deliberately persists beyond its mission; re-submitting the already
 * gated prompt is the product's explicit operator reactivation path.
 */
export async function ensureLiveDemoAgentActive(page: Page): Promise<string | null> {
  if (!isLiveStack) return null

  return page.evaluate(async ({ agentId }) => {
    const agentUrl = `/api/agents/${encodeURIComponent(agentId)}`
    const readAgent = async (): Promise<{
      active_prompt_version_id: string | null
      status: string
    }> => {
      const response = await fetch(agentUrl, { cache: 'no-store' })
      if (!response.ok) {
        throw new Error(
          `demo-agent read failed with status ${response.status.toString()}`,
        )
      }
      return response.json() as Promise<{
        active_prompt_version_id: string | null
        status: string
      }>
    }

    const before = await readAgent()
    if (before.status === 'active') return before.status
    if (before.status !== 'frozen' || before.active_prompt_version_id === null) {
      throw new Error(`demo agent cannot be reactivated from state ${before.status}`)
    }

    const response = await fetch(`${agentUrl}/activate`, {
      body: JSON.stringify({
        prompt_version_id: before.active_prompt_version_id,
      }),
      headers: { 'Content-Type': 'application/json' },
      method: 'POST',
    })
    const activation = await response.json() as { activated?: boolean }
    if (!response.ok || activation.activated !== true) {
      throw new Error(
        `demo-agent reactivation failed with status ${response.status.toString()}`,
      )
    }

    const after = await readAgent()
    if (after.status !== 'active') {
      throw new Error(`demo agent remained in state ${after.status}`)
    }
    return before.status
  }, { agentId: DEMO_AGENT_ID })
}

/** Complete the real API's draft setup before making stream assertions. */
export async function startLiveMission(
  page: Page,
  attackSimulation: boolean,
): Promise<void> {
  await page.getByRole('button', { name: 'New mission' }).click()
  const compromiseSwitch = page.getByRole('switch', {
    name: /simulate_compromised_model/u,
  })
  await expect(compromiseSwitch).toBeVisible()

  if ((await compromiseSwitch.isChecked()) !== attackSimulation) {
    await compromiseSwitch.click()
    await expect(compromiseSwitch).toBeChecked({ checked: attackSimulation })
  }

  const runButton = page.getByRole('button', {
    name: 'Sign mandate and run mission',
  })
  await expect(runButton).toBeEnabled()
  await runButton.click()
  await expect(page.getByTestId('mission-stream')).toBeVisible()
}
