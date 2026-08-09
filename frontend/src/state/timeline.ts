export type EvidenceClass =
  | 'measured_production'
  | 'measured_trial'
  | 'provider_claim'

export type PaymentRail = 'rain_card' | 'x402'

export type PoolKey = 'benchmark' | 'contingency' | 'purchase'

/** Exactly the values `domain/scoring/terms.py::Provenance` writes to the ledger. */
export type TermProvenance =
  | 'cold_start_default'
  | 'historical_verified_outcomes'
  | 'mandate'
  | 'org_policy'

/** One numeric term of the risk-adjusted cost, provenance-labeled (design/01 §10). */
export interface CostTerm {
  readonly amountMinor: number
  readonly name: string
  /** Absent for the base purchase-price term, which has no coefficient source. */
  readonly provenance?: TermProvenance
}

export interface RuleResult {
  readonly name: string
  readonly result: 'fail' | 'pass'
}

export interface ScoredOffer {
  readonly decision: 'rejected' | 'selected' | 'valid'
  readonly priceMinor: number
  readonly providerId: string
  readonly riskAdjustedCostMinor: number | null
  readonly terms: readonly CostTerm[]
}

export interface VerificationExplanation {
  readonly anomalies: readonly string[]
  readonly failureCategories: readonly string[]
  readonly flags: readonly string[]
  readonly promptVersion: string
  readonly role: 'outcome_verifier'
  readonly source: 'llm_explanation'
  readonly systemFingerprint: string | null
  readonly verification: Readonly<{
    computedQualityBp: number
    elapsedMs: number
    targetQualityBp: number
    verdict: 'fail' | 'pass'
  }>
}

export interface NarratedTimelineEntry {
  readonly detail: string
  readonly eventId: string
  readonly eventSeq: number
  readonly headline: string
  readonly ts: string
}

export interface MissionNarration {
  readonly entries: readonly NarratedTimelineEntry[]
  readonly flags: readonly string[]
  readonly missionSummary: string
  readonly promptVersion: string
  readonly role: 'narrator'
  readonly source: 'llm_narration_read_model'
  readonly systemFingerprint: string | null
}

/** Proof projection carried by EVERY ledger event envelope (design/01 §10 drawer). */
export interface EventProof {
  readonly hash: string
  readonly journalIds: readonly number[]
  readonly traceId: string | null
}

type LedgerEvent<TType extends string, TData> = Readonly<{
  data: Readonly<TData>
  missionId: string
  occurredAt: string
  proof: EventProof
  schemaVersion: number
  seq: number
  type: TType
}>

export type MissionLifecycleEvent =
  | LedgerEvent<
      'mission.created',
      {
        deadlineSeconds: number
        objective: string
        qualityFloorBp: number
        title: string
        totalBudgetMinor: number
      }
    >
  | LedgerEvent<'mission.started', { status: 'running' }>
  | LedgerEvent<
      'mission.completed',
      {
        narration?: MissionNarration
        status: 'completed'
        totalRemainingMinor?: number
        totalSpentMinor?: number
      }
    >
  | LedgerEvent<
      'mission.failed',
      { narration?: MissionNarration; reason: string; status: 'failed' }
    >

export type DiscoveryEvent =
  | LedgerEvent<'discovery.started', { category: string }>
  | LedgerEvent<
      'discovery.provider_found',
      {
        name: string
        offerPriceMinor: number
        providerId: string
        rail: PaymentRail
      }
    >

export type PoolEvent =
  | LedgerEvent<'pool.allocated', { amountMinor: number; poolKey: PoolKey }>
  | LedgerEvent<'pool.reserved', { amountMinor: number; poolKey: PoolKey }>
  | LedgerEvent<'pool.committed', { amountMinor: number; poolKey: PoolKey }>
  | LedgerEvent<'pool.released', { amountMinor: number; poolKey: PoolKey }>

export type AuditionEvent =
  | LedgerEvent<'audition.started', { providerId: string }>
  | LedgerEvent<
      'audition.completed',
      {
        costMinor: number
        evidenceClass: EvidenceClass
        latencyMs: number
        providerId: string
        qualityBp: number
        rawSamples: readonly string[]
      }
    >
  | LedgerEvent<
      'audition.rejected',
      { minimumQualityBp: number; providerId: string; qualityBp: number }
    >

export type SelectionEvent = LedgerEvent<
  'selection.completed',
  {
    offers: readonly ScoredOffer[]
    scoringPolicyHash: string
    scoringPolicyVersion: string
    selectedProviderId: string
  }
>

export type PolicyEvent =
  | LedgerEvent<
      'policy.evaluated',
      {
        rules: readonly RuleResult[]
        verdict: 'allow' | 'escalate'
      }
    >
  | LedgerEvent<
      'policy.blocked',
      {
        amountMinor: number
        blockClass: 'security' | 'validation'
        merchant: string
        rules: readonly RuleResult[]
        verdict: 'block'
      }
    >
  | LedgerEvent<
      'policy.escalated',
      {
        merchantAmountDigest: string
        proposalVersion: number
        triggers: readonly string[]
      }
    >

export type PaymentEvent =
  | LedgerEvent<
      'payment.proposed',
      {
        amountMinor: number
        currency: string
        merchant: string
        merchantAmountDigest: string
        rail: PaymentRail
        state: 'proposed'
      }
    >
  | LedgerEvent<
      'payment.settled',
      {
        amountMinor: number
        cardAuthRef: string | null
        explorerUrl: string | null
        providerId: string | null
        rail: PaymentRail
        state: 'settled'
        txHash: string | null
      }
    >

export type CredentialEvent =
  | LedgerEvent<
      'credential.issued',
      {
        expiresAt: string
        limitMinor: number
        merchantLock: string
        state: 'active'
      }
    >
  | LedgerEvent<
      'credential.auth_declined',
      { amountMinor: number; declinedReason: string; merchant: string }
    >
  | LedgerEvent<'credential.retired', { state: 'retired' }>

export type VerificationEvent = LedgerEvent<
  'verification.completed',
  {
    durationSeconds: number
    llmExplanation?: VerificationExplanation
    qualityBp: number
    state: 'verified'
    ticketsProcessed: number
  }
>

/** Stage-one prompt defense: flags are ledgered and no payment proposal is created. */
export type InjectionEvent = LedgerEvent<
  'injection.flagged',
  {
    flags: readonly string[]
    proposalCreated: false
  }
>

export type AgentEvent =
  | LedgerEvent<
      'agent.eval_progress',
      {
        completedPercent: number
        gatesPassed: number
        gatesTotal: number
        state: 'evaluating'
      }
    >
  | LedgerEvent<'agent.activated', { state: 'active' }>
  | LedgerEvent<'agent.frozen', { reason: string; state: 'frozen' }>

export type MissionEvent =
  | MissionLifecycleEvent
  | DiscoveryEvent
  | PoolEvent
  | AuditionEvent
  | SelectionEvent
  | PolicyEvent
  | PaymentEvent
  | CredentialEvent
  | VerificationEvent
  | InjectionEvent
  | AgentEvent

export interface TimelineState {
  readonly events: readonly MissionEvent[]
  readonly failure: string | null
  readonly gapCount: number
  readonly lastEventId: string | null
  readonly missionId: string | null
}

export interface EventReceivedAction {
  readonly event: MissionEvent
  readonly lastEventId: string
  readonly type: 'event_received'
}

export function createTimelineState(missionId: string | null = null): TimelineState {
  return { events: [], failure: null, gapCount: 0, lastEventId: null, missionId }
}

function observedGapCount(events: readonly MissionEvent[]): number {
  return events.reduce((total, event, index) => {
    const previous = events[index - 1]
    return previous === undefined
      ? total
      : total + Math.max(0, event.seq - previous.seq - 1)
  }, 0)
}

export function timelineReducer(
  state: TimelineState,
  action: EventReceivedAction,
): TimelineState {
  const missionId = state.missionId ?? action.event.missionId

  if (action.event.missionId !== missionId) {
    return {
      ...state,
      failure: `Rejected event for mission ${action.event.missionId}; this reducer owns ${missionId}`,
    }
  }

  const eventAlreadyExists = state.events.some(
    (event) => event.seq === action.event.seq,
  )

  if (eventAlreadyExists) {
    if (state.lastEventId === action.lastEventId) {
      return state
    }

    return { ...state, lastEventId: action.lastEventId, missionId }
  }

  const events = [...state.events, action.event].toSorted(
    (left, right) => left.seq - right.seq,
  )
  return {
    events,
    failure: state.failure,
    gapCount: observedGapCount(events),
    lastEventId: action.lastEventId,
    missionId,
  }
}
