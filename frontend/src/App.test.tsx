import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import App from './App'
import type { ApiFetch } from './lib/api'
import { DEMO_MISSION_EVENTS } from './state/demoEvents'
import { required } from './test/required'

const MISSION = {
  attack_simulation_enabled: true,
  id: '00000000-0000-0000-0000-000000000001',
  minimum_quality_bp: 9_500,
  objective: 'process_support_ticket_batch',
  status: 'active',
  total_budget_minor: 2_000,
} as const

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    headers: { 'content-type': 'application/json' },
    status,
  })
}

class StubEventSource {
  static instances: StubEventSource[] = []
  closed = false
  onerror: ((event: Event) => void) | null = null
  onmessage: ((event: MessageEvent<string>) => void) | null = null
  onopen: ((event: Event) => void) | null = null
  readonly url: string

  constructor(url: string | URL) {
    this.url = url.toString()
    StubEventSource.instances.push(this)
  }

  close(): void { this.closed = true }
  emit(event: unknown, lastEventId = '1'): void {
    this.onmessage?.(new MessageEvent('message', {
      data: typeof event === 'string' ? event : JSON.stringify(event),
      lastEventId,
    }))
  }
  fail(): void { this.onerror?.(new Event('error')) }
  open(): void { this.onopen?.(new Event('open')) }
}

afterEach(() => {
  window.history.replaceState({}, '', '/')
  vi.unstubAllGlobals()
  StubEventSource.instances = []
})

describe('App', () => {
  it('drives all six designer views, proofs, fixture replay, and fixture creation', async () => {
    const user = userEvent.setup()
    window.history.replaceState({}, '', '/?fixture=1')
    render(<App />)

    expect(await screen.findByRole('heading', { name: 'Process multilingual support tickets' })).toBeInTheDocument()
    const side = screen.getByRole('navigation', { name: 'Mission views' })
    await user.click(screen.getByTestId('timeline-event-01'))
    await user.click(screen.getByRole('button', { name: 'Proof' }))
    expect(screen.getByRole('dialog')).toHaveTextContent('mission.created')
    await user.click(screen.getByRole('button', { name: 'CLOSE' }))
    const tabs = screen.getByRole('navigation', { name: 'Mission sections' })
    await user.click(within(tabs).getByRole('button', { name: 'Provider Tournament' }))
    expect(screen.getByTestId('tournament-view')).toHaveTextContent('LegacyBatch')
    await user.click(within(side).getByRole('button', { name: 'Security Block' }))
    expect(screen.getByTestId('attack-view')).toHaveTextContent('Nothing moved')
    await user.click(screen.getByRole('button', { name: /OPEN THE BLOCK/u }))
    expect(screen.getByRole('dialog')).toHaveTextContent('policy.blocked')
    await user.click(screen.getByRole('button', { name: 'CLOSE' }))

    await user.click(within(side).getByRole('button', { name: 'Reconciliation' }))
    const proofButtons = screen.getAllByRole('button', { name: 'open journal proof' })
    await user.click(required(proofButtons[0]))
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'CLOSE' }))
    const transaction = screen.getByRole('button', { name: '0xexactflow-audition' })
    await user.click(transaction)
    expect(screen.getByRole('dialog')).toHaveTextContent('payment.settled')
    await user.click(screen.getByRole('button', { name: 'CLOSE' }))

    await user.click(screen.getByRole('button', { name: 'Missions' }))
    expect(screen.getByTestId('home-view')).toHaveTextContent('96.40%')
    await user.click(within(screen.getByTestId('home-view')).getByRole('button', { name: 'New mission' }))
    await user.click(screen.getByRole('button', { name: 'Discard' }))
    await user.click(screen.getByRole('button', { name: /Process multilingual support tickets/u }))
    expect(screen.getByTestId('mission-stream')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Replay run' }))
    expect(await screen.findByTestId('timeline-event-37')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'New mission' }))
    await user.click(screen.getByRole('button', { name: 'Sign mandate and run mission' }))
    expect(await screen.findByTestId('mission-stream')).toBeInTheDocument()
  })

  it('posts the form through the real client, opens SSE, handles data and transport errors', async () => {
    const user = userEvent.setup()
    const fetcher = vi.fn<ApiFetch>((input) => {
      const request = input instanceof Request ? input : new Request(input)
      const path = new URL(request.url).pathname
      if (path === '/api/missions') return Promise.resolve(jsonResponse(MISSION, 201))
      if (path.endsWith('/attack-simulation')) {
        return Promise.resolve(jsonResponse({ enabled: true, mission_id: MISSION.id }))
      }
      if (path.endsWith('/run')) return Promise.resolve(jsonResponse(MISSION, 202))
      if (path.endsWith(`/missions/${MISSION.id}`)) return Promise.resolve(jsonResponse(MISSION))
      return Promise.resolve(jsonResponse({}, 404))
    })
    vi.stubGlobal('fetch', fetcher)
    vi.stubGlobal('EventSource', StubEventSource)
    render(<App />)

    await user.click(screen.getByRole('button', { name: 'New mission' }))
    await user.click(screen.getByRole('button', { name: 'Sign mandate and run mission' }))
    const source = await waitFor(() => required(StubEventSource.instances[0]))
    expect(source.url).toContain(`/api/missions/${MISSION.id}/events`)
    source.open()
    await waitFor(() => { expect(screen.getByTestId('stream-status')).toHaveTextContent('SSE CONNECTED') })
    source.emit({ ...required(DEMO_MISSION_EVENTS[0]), missionId: MISSION.id })
    expect(await screen.findByTestId('timeline-event-01')).toBeInTheDocument()
    source.fail()
    await waitFor(() => { expect(screen.getByTestId('stream-status')).toHaveTextContent('SSE INTERRUPTED') })
    source.open()
    source.emit({
      ...required(DEMO_MISSION_EVENTS.find((event) => event.type === 'credential.auth_declined')),
      missionId: MISSION.id,
    }, '29')
    await user.click(within(screen.getByRole('navigation', { name: 'Mission views' })).getByRole('button', { name: 'Reconciliation' }))
    await user.click(screen.getByRole('button', { name: 'open journal proof' }))
    expect(screen.getByRole('dialog')).toHaveTextContent('credential.auth_declined')
    await user.click(screen.getByRole('button', { name: 'CLOSE' }))
    await user.click(within(screen.getByRole('navigation', { name: 'Mission views' })).getByRole('button', { name: 'Provider Tournament' }))
    expect(screen.getByText(/No measured candidate evidence/u)).toBeInTheDocument()
    source.emit({
      ...required(DEMO_MISSION_EVENTS.find((event) => event.type === 'policy.blocked')),
      missionId: MISSION.id,
    }, '34')
    await user.click(within(screen.getByRole('navigation', { name: 'Mission views' })).getByRole('button', { name: 'Security Block' }))
    expect(screen.getByTestId('attack-view')).not.toHaveTextContent('UNTRUSTED · AGENT PROPOSAL')
    source.emit('{not json', 'bad')
    await waitFor(() => { expect(screen.getByTestId('stream-status')).toHaveTextContent('SSE DATA REJECTED') })
    expect(fetcher.mock.calls.map(([input]) => (input instanceof Request ? input : new Request(input)).method)).toEqual([
      'POST', 'POST', 'POST', 'GET',
    ])
  })

  it('shows typed API error codes and the generic unavailable fallback', async () => {
    const user = userEvent.setup()
    const typedFetcher = vi.fn<ApiFetch>(() => Promise.resolve(jsonResponse({
      error: { code: 'bad_mandate', details: [], message: 'Mandate rejected' },
    }, 422)))
    vi.stubGlobal('fetch', typedFetcher)
    const { unmount } = render(<App />)
    await user.click(screen.getByRole('button', { name: 'New mission' }))
    await user.click(screen.getByRole('button', { name: 'Sign mandate and run mission' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('bad_mandate')
    expect(screen.getByRole('alert')).toHaveTextContent('Mandate rejected')
    unmount()

    vi.stubGlobal('fetch', vi.fn<ApiFetch>(() => Promise.resolve(jsonResponse({
      error: { details: [], message: 'Plain rejection' },
    }, 400))))
    const withoutCode = render(<App />)
    await user.click(screen.getByRole('button', { name: 'New mission' }))
    await user.click(screen.getByRole('button', { name: 'Sign mandate and run mission' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('HTTP 400')
    withoutCode.unmount()

    vi.stubGlobal('fetch', vi.fn<ApiFetch>(() => Promise.reject(new Error('offline'))))
    render(<App />)
    await user.click(screen.getByRole('button', { name: 'New mission' }))
    await user.click(screen.getByRole('button', { name: 'Sign mandate and run mission' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('live API is unavailable')
  })
})
