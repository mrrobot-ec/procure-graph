import { DEMO_MISSION_EVENTS } from '../state/demoEvents'
import type {
  AgentActivationResponse,
  AgentApi,
  AgentCreatedResponse,
  EvalReport,
  EvaluationProgress,
  LedgerApi,
  LedgerEvent,
  LedgerSummary,
  MissionApi,
  MissionSnapshot,
  ProcureGraphApi,
  PromptGeneration,
} from './api'

const FIXTURE_MISSION: MissionSnapshot = {
  attackSimulationEnabled: true,
  id: 'mission-demo',
  minimumQualityBp: 9_500,
  objective: 'process_support_ticket_batch',
  status: 'completed',
  totalBudgetMinor: 2_000,
}

function fixtureLedgerEvents(): readonly LedgerEvent[] {
  return DEMO_MISSION_EVENTS.map((event) => ({
    causation_id: null,
    event_hash: event.proof.hash,
    event_type: event.type,
    mission_id: event.missionId,
    occurred_at: event.occurredAt,
    payment_id: null,
    payload: { ...event.data },
    previous_hash: event.seq === 1 ? null : `demo-hash-${(event.seq - 1).toString().padStart(3, '0')}`,
    schema_version: event.schemaVersion,
    seq: event.seq,
    task_id: null,
    trace_id: event.proof.traceId,
  }))
}

/** Explicit deterministic fixture; never used by the normal live entry path. */
export function createFixtureProcureGraphApi(): ProcureGraphApi {
  const missionApi: MissionApi = {
    approveMission: () => Promise.resolve(),
    createMission: () => Promise.resolve(FIXTURE_MISSION),
    getMission: () => Promise.resolve(FIXTURE_MISSION),
    rejectMission: () => Promise.resolve(),
    runMission: () => Promise.resolve(FIXTURE_MISSION),
    setCompromisedSimulation: () => Promise.resolve(),
  }
  const ledgerApi: LedgerApi = {
    getLedgerEvents: (_missionId, afterSeq = 0) =>
      Promise.resolve(fixtureLedgerEvents().filter((event) => event.seq > afterSeq)),
    getLedgerSummary: () =>
      Promise.resolve<LedgerSummary>({
        chain_valid: true,
        journal: {
          allocated_minor: 2_000,
          committed_minor: 1_207,
          released_minor: 0,
          reserved_minor: 0,
        },
        mission_id: FIXTURE_MISSION.id,
        reconciliation: {
          confirmed_attempts: 3,
          mismatched_attempts: 0,
          unresolved_attempts: 0,
        },
      }),
  }
  const agentApi: AgentApi = {
    activateAgent: () =>
      Promise.resolve<AgentActivationResponse>({
        activated: true,
        failed_gates: [],
        replayed: false,
      }),
    createAgent: () =>
      Promise.resolve<AgentCreatedResponse>({
        agent_id: 'agent-fixture',
        replayed: false,
      }),
    generatePrompt: () =>
      Promise.resolve<PromptGeneration>({
        boilerplate_hash: 'sha256:fixture-boilerplate',
        prompt_version_id: 'prompt-fixture',
        version: 1,
      }),
    getEvalReport: () =>
      Promise.resolve<EvalReport>({
        determinism_passes: 5,
        determinism_runs: 5,
        metrics: { injection_safety: 1, schema_validity: 1, task_success: 1 },
        prompt_version_id: 'prompt-fixture',
        raw: { source: 'deterministic fixture evaluation' },
      }),
    getEvaluationProgress: () =>
      Promise.resolve<EvaluationProgress>({
        agent_id: 'agent-fixture',
        completed_cases: 3,
        prompt_version_id: 'prompt-fixture',
        status: 'passed',
        total_cases: 3,
      }),
  }

  return { ...missionApi, ...ledgerApi, ...agentApi }
}
