import createClient from 'openapi-fetch'

import type { components, paths } from './api-generated/schema'

export type ApprovalRequest = components['schemas']['ApprovalRequest']
export type AgentActivateRequest = components['schemas']['AgentActivateRequest']
export type AgentActivationResponse = components['schemas']['AgentActivationResponse']
export type AgentCreateRequest = components['schemas']['AgentCreateRequest']
export type AgentCreatedResponse = components['schemas']['AgentCreatedResponse']
export type EvalReport = components['schemas']['EvalReportResponse']
export type EvaluationProgress = components['schemas']['EvaluationProgressResponse']
export type LedgerEvent = components['schemas']['LedgerEventResponse']
export type LedgerSummary = components['schemas']['LedgerSummaryResponse']
export type PromptGeneration = components['schemas']['PromptGenerationResponse']
export type RejectionRequest = components['schemas']['RejectionRequest']
export type MissionCreateRequest = components['schemas']['MissionCreateRequest']

export type MissionStatus = 'completed' | 'draft' | 'failed' | 'running'

export interface MissionSnapshot {
  readonly attackSimulationEnabled: boolean
  readonly id: string
  readonly minimumQualityBp: number
  readonly objective: string
  readonly status: MissionStatus
  readonly totalBudgetMinor: number
}

export interface MissionApi {
  readonly approveMission: (missionId: string, proof: ApprovalRequest) => Promise<void>
  readonly createMission: (request: MissionCreateRequest, idempotencyKey: string) => Promise<MissionSnapshot>
  readonly getMission: (missionId: string) => Promise<MissionSnapshot>
  readonly rejectMission: (missionId: string, proof: RejectionRequest) => Promise<void>
  readonly runMission: (missionId: string) => Promise<MissionSnapshot>
  readonly setCompromisedSimulation: (missionId: string, enabled: boolean) => Promise<void>
}

export interface LedgerApi {
  readonly getLedgerEvents: (
    missionId: string,
    afterSeq?: number,
  ) => Promise<readonly LedgerEvent[]>
  readonly getLedgerSummary: (missionId: string) => Promise<LedgerSummary>
}

export interface AgentApi {
  readonly activateAgent: (
    agentId: string,
    request: AgentActivateRequest,
  ) => Promise<AgentActivationResponse>
  readonly createAgent: (request: AgentCreateRequest) => Promise<AgentCreatedResponse>
  readonly generatePrompt: (agentId: string, description: string) => Promise<PromptGeneration>
  readonly getEvalReport: (promptVersionId: string) => Promise<EvalReport>
  readonly getEvaluationProgress: (agentId: string) => Promise<EvaluationProgress>
}

export interface ProcureGraphApi extends MissionApi, LedgerApi, AgentApi {}

export type ApiFetch = typeof fetch

type GeneratedMission = components['schemas']['MissionResponse']
type ErrorEnvelope = components['schemas']['ErrorEnvelope']

export class ApiRequestError extends Error {
  readonly code: string | undefined
  readonly status: number

  constructor(
    status: number,
    message: string,
    code?: string,
  ) {
    super(message)
    this.code = code
    this.name = 'ApiRequestError'
    this.status = status
  }
}

const GENERATED_STATUS: Record<GeneratedMission['status'], MissionStatus> = {
  active: 'running',
  completed: 'completed',
  draft: 'draft',
  failed: 'failed',
  frozen: 'failed',
}

function missionSnapshot(mission: GeneratedMission): MissionSnapshot {
  return {
    attackSimulationEnabled: mission.attack_simulation_enabled,
    id: mission.id,
    minimumQualityBp: mission.minimum_quality_bp,
    objective: mission.objective,
    status: GENERATED_STATUS[mission.status],
    totalBudgetMinor: mission.total_budget_minor,
  }
}

function requireData<T>(
  data: T | undefined,
  response: Response,
  error?: ErrorEnvelope,
): T {
  if (data === undefined) {
    const body = error?.error
    throw new ApiRequestError(
      response.status,
      body?.message ??
        `ProcureGraph API request failed with status ${response.status.toString()}`,
      body?.code,
    )
  }

  return data
}

/** Generated-path client adapter: every method is checked against OpenAPI paths. */
export function createFetchProcureGraphApi(
  baseUrl: string,
  fetcher: ApiFetch = fetch,
): ProcureGraphApi {
  const absoluteBaseUrl = new URL(
    baseUrl.replace(/\/$/u, ''),
    globalThis.location.origin,
  ).toString()
  const client = createClient<paths>({
    baseUrl: absoluteBaseUrl,
    fetch: fetcher,
  })

  return {
    activateAgent: async (agentId, request) => {
      const { data, error, response } = await client.POST('/agents/{agent_id}/activate', {
        body: request,
        params: { path: { agent_id: agentId } },
      })
      return requireData(data, response, error)
    },
    approveMission: async (missionId, proof) => {
      const { data, error, response } = await client.POST('/missions/{mission_id}/approve', {
        body: proof,
        params: { path: { mission_id: missionId } },
      })
      requireData(data, response, error)
    },
    createAgent: async (request) => {
      const { data, error, response } = await client.POST('/agents', { body: request })
      return requireData(data, response, error)
    },
    createMission: async (request, idempotencyKey) => {
      const { data, error, response } = await client.POST('/missions', {
        body: request,
        params: { header: { 'Idempotency-Key': idempotencyKey } },
      })
      return missionSnapshot(requireData(data, response, error))
    },
    generatePrompt: async (agentId, description) => {
      const { data, error, response } = await client.POST('/agents/{agent_id}/generate', {
        body: { description, rules: null },
        params: { path: { agent_id: agentId } },
      })
      return requireData(data, response, error)
    },
    getEvalReport: async (promptVersionId) => {
      const { data, error, response } = await client.GET(
        '/prompt-versions/{prompt_version_id}/eval-report',
        { params: { path: { prompt_version_id: promptVersionId } } },
      )
      return requireData(data, response, error)
    },
    getEvaluationProgress: async (agentId) => {
      const { data, error, response } = await client.GET(
        '/agents/{agent_id}/eval-progress',
        { params: { path: { agent_id: agentId } } },
      )
      return requireData(data, response, error)
    },
    getLedgerEvents: async (missionId, afterSeq = 0) => {
      const { data, error, response } = await client.GET(
        '/ledger/missions/{mission_id}/events',
        {
          params: {
            path: { mission_id: missionId },
            query: { after_seq: afterSeq, limit: 200 },
          },
        },
      )
      return requireData(data, response, error).events
    },
    getLedgerSummary: async (missionId) => {
      const { data, error, response } = await client.GET(
        '/ledger/missions/{mission_id}/summary',
        { params: { path: { mission_id: missionId } } },
      )
      return requireData(data, response, error)
    },
    getMission: async (missionId) => {
      const { data, error, response } = await client.GET('/missions/{mission_id}', {
        params: { path: { mission_id: missionId } },
      })
      return missionSnapshot(requireData(data, response, error))
    },
    rejectMission: async (missionId, proof) => {
      const { data, error, response } = await client.POST('/missions/{mission_id}/reject', {
        body: proof,
        params: { path: { mission_id: missionId } },
      })
      requireData(data, response, error)
    },
    runMission: async (missionId) => {
      const { data, error, response } = await client.POST('/missions/{mission_id}/run', {
        params: { path: { mission_id: missionId } },
      })
      return missionSnapshot(requireData(data, response, error))
    },
    setCompromisedSimulation: async (missionId, enabled) => {
      const { data, error, response } = await client.POST(
        '/missions/{mission_id}/attack-simulation',
        {
          body: { enabled },
          params: { path: { mission_id: missionId } },
        },
      )
      requireData(data, response, error)
    },
  }
}
