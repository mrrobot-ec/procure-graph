import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiRequestError, createFetchProcureGraphApi, type ApiFetch } from './api'

const generatedMission = {
  attack_simulation_enabled: false,
  id: 'mission/demo',
  minimum_quality_bp: 9_000,
  objective: 'process_support_ticket_batch',
  status: 'draft',
  total_budget_minor: 2_000,
} as const

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    headers: { 'content-type': 'application/json' },
    status,
  })
}

function requestOf(input: RequestInfo | URL, init?: RequestInit): Request {
  return input instanceof Request ? input : new Request(input, init)
}

function fullApiFetcher(requests: Request[]): ApiFetch {
  return vi.fn<ApiFetch>(async (input, init) => {
    const request = await Promise.resolve(requestOf(input, init))
    requests.push(request)
    const path = new URL(request.url).pathname

    if (path === '/api/missions' && request.method === 'POST') {
      return jsonResponse(generatedMission, 201)
    }
    if (path.endsWith('/run')) {
      return jsonResponse({ ...generatedMission, status: 'completed' }, 202)
    }
    if (path.endsWith('/attack-simulation')) {
      return jsonResponse({ enabled: true, mission_id: generatedMission.id })
    }
    if (path.endsWith('/approve')) {
      return jsonResponse({ decision: 'approved', mission_id: generatedMission.id, proposal_id: 'p1' })
    }
    if (path.endsWith('/reject')) {
      return jsonResponse({ decision: 'rejected', mission_id: generatedMission.id, proposal_id: 'p1' })
    }
    if (path === '/api/missions/mission%2Fdemo') {
      return jsonResponse({ ...generatedMission, status: 'active' })
    }
    if (path === '/api/agents' && request.method === 'POST') {
      return jsonResponse({ agent_id: 'agent-1', replayed: false }, 201)
    }
    if (path.endsWith('/generate')) {
      return jsonResponse({ boilerplate_hash: 'hash', prompt_version_id: 'prompt-1', version: 1 }, 202)
    }
    if (path.endsWith('/eval-progress')) {
      return jsonResponse({ agent_id: 'agent-1', completed_cases: 3, prompt_version_id: 'prompt-1', status: 'passed', total_cases: 3 })
    }
    if (path.endsWith('/eval-report')) {
      return jsonResponse({ determinism_passes: 5, determinism_runs: 5, metrics: { safe: 1 }, prompt_version_id: 'prompt-1', raw: {} })
    }
    if (path.endsWith('/activate')) {
      return jsonResponse({ activated: true, failed_gates: [], replayed: false })
    }
    if (path.endsWith('/events')) {
      return jsonResponse({ events: [], next_seq: null })
    }
    if (path.endsWith('/summary')) {
      return jsonResponse({ chain_valid: true, journal: { allocated_minor: 2_000, committed_minor: 0, released_minor: 0, reserved_minor: 0 }, mission_id: generatedMission.id, reconciliation: { confirmed_attempts: 0, mismatched_attempts: 0, unresolved_attempts: 0 } })
    }

    return jsonResponse({}, 404)
  })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('createFetchProcureGraphApi', () => {
  it('drives every generated mission, ledger, and agent endpoint', async () => {
    const requests: Request[] = []
    const api = createFetchProcureGraphApi('/api/', fullApiFetcher(requests))
    const proof = {
      approver: 'operator',
      decided_at: '2026-08-04T16:00:00.000Z',
      merchant_amount_digest: 'digest',
      proposal_id: 'p1',
      proposal_version: 2,
    }

    await expect(api.createMission({ nl_request: 'do work' }, 'cmd-1')).resolves.toMatchObject({
      id: generatedMission.id,
      status: 'draft',
    })
    await expect(api.getMission(generatedMission.id)).resolves.toMatchObject({ status: 'running' })
    await expect(api.runMission(generatedMission.id)).resolves.toMatchObject({ status: 'completed' })
    await api.setCompromisedSimulation(generatedMission.id, true)
    await api.approveMission(generatedMission.id, proof)
    await api.rejectMission(generatedMission.id, proof)
    await expect(api.getLedgerEvents(generatedMission.id, 4)).resolves.toEqual([])
    await expect(api.getLedgerEvents(generatedMission.id)).resolves.toEqual([])
    await expect(api.getLedgerSummary(generatedMission.id)).resolves.toMatchObject({ chain_valid: true })
    await expect(api.createAgent({ description: 'd', name: 'n', rules: [] })).resolves.toMatchObject({ agent_id: 'agent-1' })
    await expect(api.generatePrompt('agent-1', 'd')).resolves.toMatchObject({ prompt_version_id: 'prompt-1' })
    await expect(api.getEvaluationProgress('agent-1')).resolves.toMatchObject({ status: 'passed' })
    await expect(api.getEvalReport('prompt-1')).resolves.toMatchObject({ determinism_runs: 5 })
    await expect(api.activateAgent('agent-1', { prompt_version_id: 'prompt-1' })).resolves.toMatchObject({ activated: true })

    expect(requests[0]?.headers.get('Idempotency-Key')).toBe('cmd-1')
    expect(await requests[0]?.json()).toEqual({ nl_request: 'do work' })
    // Browser code remains credential-free: the shipped nginx boundary owns
    // operator authentication on its private upstream hop.
    expect(requests.every((request) => !request.headers.has('Authorization'))).toBe(true)
    expect(requests.some((request) => request.url.includes('after_seq=4&limit=200'))).toBe(true)
  })

  it('reports generated-client errors with the HTTP status', async () => {
    const fetcher = vi.fn<ApiFetch>().mockResolvedValue(jsonResponse({}, 503))
    const api = createFetchProcureGraphApi('/api', fetcher)

    await expect(api.getMission('mission-demo')).rejects.toThrow('status 503')
  })

  it('preserves structured mission creation errors for the UI', async () => {
    const fetcher = vi.fn<ApiFetch>().mockResolvedValue(
      jsonResponse(
        {
          error: {
            code: 'invalid_mission',
            message: 'Missing required mandate facts: allowed_categories.',
          },
        },
        422,
      ),
    )
    const api = createFetchProcureGraphApi('/api', fetcher)

    await expect(api.createMission({ nl_request: 'ambiguous work' }, 'cmd-error')).rejects.toEqual(
      new ApiRequestError(
        422,
        'Missing required mandate facts: allowed_categories.',
        'invalid_mission',
      ),
    )
  })

  it('preserves structured run, toggle, and approval errors for the UI', async () => {
    const fetcher = vi.fn<ApiFetch>().mockImplementation(() =>
      Promise.resolve(
        jsonResponse(
          {
            error: {
              code: 'mission_conflict',
              message: 'Mission state changed.',
            },
          },
          409,
        ),
      ),
    )
    const api = createFetchProcureGraphApi('/api', fetcher)
    const proof = {
      approver: 'operator',
      decided_at: '2026-08-04T16:00:00.000Z',
      merchant_amount_digest: 'digest',
      proposal_id: 'p1',
      proposal_version: 2,
    }
    const expected = new ApiRequestError(
      409,
      'Mission state changed.',
      'mission_conflict',
    )

    await expect(api.runMission('mission-1')).rejects.toEqual(expected)
    await expect(
      api.setCompromisedSimulation('mission-1', true),
    ).rejects.toEqual(expected)
    await expect(api.approveMission('mission-1', proof)).rejects.toEqual(expected)
    await expect(api.rejectMission('mission-1', proof)).rejects.toEqual(expected)
    await expect(api.getLedgerEvents('mission-1')).rejects.toEqual(expected)
  })

  it('uses global fetch when the boundary is not injected', async () => {
    const fetcher = fullApiFetcher([])
    vi.stubGlobal('fetch', fetcher)
    const api = createFetchProcureGraphApi('/api')

    await expect(api.getMission('mission/demo')).resolves.toMatchObject({
      status: 'running',
    })
  })

  it('maps failed and frozen missions to failed UI state', async () => {
    const fetcher = vi
      .fn<ApiFetch>()
      .mockResolvedValueOnce(jsonResponse({ ...generatedMission, status: 'failed' }))
      .mockResolvedValueOnce(jsonResponse({ ...generatedMission, status: 'frozen' }))
    const api = createFetchProcureGraphApi('/api', fetcher)

    await expect(api.getMission('one')).resolves.toMatchObject({ status: 'failed' })
    await expect(api.getMission('two')).resolves.toMatchObject({ status: 'failed' })
  })
})
