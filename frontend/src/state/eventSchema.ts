import { z } from 'zod'

import type { MissionEvent } from './timeline'

const safeInteger = z.number().int().min(Number.MIN_SAFE_INTEGER).max(Number.MAX_SAFE_INTEGER)
const nonNegativeInteger = safeInteger.nonnegative()
const positiveInteger = safeInteger.positive()
const nonEmptyString = z.string().min(1)
const nullableNonEmptyString = nonEmptyString.nullable()
const paymentRail = z.enum(['rain_card', 'x402'])
const poolKey = z.enum(['benchmark', 'contingency', 'purchase'])
const ruleResult = z.object({
  name: nonEmptyString,
  result: z.enum(['fail', 'pass']),
}).strict()
const costTerm = z.object({
  amountMinor: safeInteger,
  name: nonEmptyString,
  provenance: z.enum([
    'cold_start_default',
    'historical_verified_outcomes',
    'mandate',
    'org_policy',
  ]).optional(),
}).strict()
const scoredOffer = z.object({
  decision: z.enum(['rejected', 'selected', 'valid']),
  priceMinor: nonNegativeInteger,
  providerId: nonEmptyString,
  riskAdjustedCostMinor: safeInteger.nullable(),
  terms: z.array(costTerm),
}).strict()
const verificationExplanation = z.object({
  anomalies: z.array(z.string()),
  failureCategories: z.array(z.string()),
  flags: z.array(z.string()),
  promptVersion: nonEmptyString,
  role: z.literal('outcome_verifier'),
  source: z.literal('llm_explanation'),
  systemFingerprint: nullableNonEmptyString,
  verification: z.object({
    computedQualityBp: nonNegativeInteger,
    elapsedMs: nonNegativeInteger,
    targetQualityBp: nonNegativeInteger,
    verdict: z.enum(['fail', 'pass']),
  }).strict(),
}).strict()
const narration = z.object({
  entries: z.array(z.object({
    detail: z.string(),
    eventId: nonEmptyString,
    eventSeq: positiveInteger,
    headline: z.string(),
    ts: z.iso.datetime({ offset: true }),
  }).strict()),
  flags: z.array(z.string()),
  missionSummary: z.string(),
  promptVersion: nonEmptyString,
  role: z.literal('narrator'),
  source: z.literal('llm_narration_read_model'),
  systemFingerprint: nullableNonEmptyString,
}).strict()

const proof = z.object({
  hash: nonEmptyString,
  journalIds: z.array(nonNegativeInteger),
  traceId: nullableNonEmptyString,
}).strict()

function event<TType extends MissionEvent['type'], TData extends z.ZodType>(
  type: TType,
  data: TData,
) {
  return z.object({
    data,
    missionId: nonEmptyString,
    occurredAt: z.iso.datetime({ offset: true }),
    proof,
    schemaVersion: z.literal(1),
    seq: positiveInteger,
    type: z.literal(type),
  }).strict()
}

/** The runtime counterpart of the public `MissionEvent` discriminated union. */
const missionEventSchema = z.discriminatedUnion('type', [
  event('mission.created', z.object({
    deadlineSeconds: nonNegativeInteger,
    objective: nonEmptyString,
    qualityFloorBp: nonNegativeInteger,
    title: nonEmptyString,
    totalBudgetMinor: nonNegativeInteger,
  }).strict()),
  event('mission.started', z.object({ status: z.literal('running') }).strict()),
  event('mission.completed', z.object({
    narration: narration.optional(),
    status: z.literal('completed'),
    totalRemainingMinor: nonNegativeInteger.optional(),
    totalSpentMinor: nonNegativeInteger.optional(),
  }).strict()),
  event('mission.failed', z.object({
    narration: narration.optional(),
    reason: nonEmptyString,
    status: z.literal('failed'),
  }).strict()),
  event('discovery.started', z.object({ category: nonEmptyString }).strict()),
  event('discovery.provider_found', z.object({
    name: nonEmptyString,
    offerPriceMinor: nonNegativeInteger,
    providerId: nonEmptyString,
    rail: paymentRail,
  }).strict()),
  event('pool.allocated', z.object({ amountMinor: nonNegativeInteger, poolKey }).strict()),
  event('pool.reserved', z.object({ amountMinor: nonNegativeInteger, poolKey }).strict()),
  event('pool.committed', z.object({ amountMinor: nonNegativeInteger, poolKey }).strict()),
  event('pool.released', z.object({ amountMinor: nonNegativeInteger, poolKey }).strict()),
  event('audition.started', z.object({ providerId: nonEmptyString }).strict()),
  event('audition.completed', z.object({
    costMinor: nonNegativeInteger,
    evidenceClass: z.enum(['measured_production', 'measured_trial', 'provider_claim']),
    latencyMs: nonNegativeInteger,
    providerId: nonEmptyString,
    qualityBp: nonNegativeInteger,
    rawSamples: z.array(z.string()),
  }).strict()),
  event('audition.rejected', z.object({
    minimumQualityBp: nonNegativeInteger,
    providerId: nonEmptyString,
    qualityBp: nonNegativeInteger,
  }).strict()),
  event('selection.completed', z.object({
    offers: z.array(scoredOffer),
    scoringPolicyHash: nonEmptyString,
    scoringPolicyVersion: nonEmptyString,
    selectedProviderId: nonEmptyString,
  }).strict()),
  event('policy.evaluated', z.object({
    rules: z.array(ruleResult),
    verdict: z.enum(['allow', 'escalate']),
  }).strict()),
  event('policy.blocked', z.object({
    amountMinor: nonNegativeInteger,
    blockClass: z.enum(['security', 'validation']),
    merchant: nonEmptyString,
    rules: z.array(ruleResult),
    verdict: z.literal('block'),
  }).strict()),
  event('policy.escalated', z.object({
    merchantAmountDigest: nonEmptyString,
    proposalVersion: positiveInteger,
    triggers: z.array(z.string()),
  }).strict()),
  event('payment.proposed', z.object({
    amountMinor: nonNegativeInteger,
    currency: nonEmptyString,
    merchant: nonEmptyString,
    merchantAmountDigest: nonEmptyString,
    rail: paymentRail,
    state: z.literal('proposed'),
  }).strict()),
  event('payment.settled', z.object({
    amountMinor: nonNegativeInteger,
    cardAuthRef: nullableNonEmptyString,
    explorerUrl: z.url().nullable(),
    providerId: nullableNonEmptyString,
    rail: paymentRail,
    state: z.literal('settled'),
    txHash: nullableNonEmptyString,
  }).strict()),
  event('credential.issued', z.object({
    expiresAt: z.iso.datetime({ offset: true }),
    limitMinor: nonNegativeInteger,
    merchantLock: nonEmptyString,
    state: z.literal('active'),
  }).strict()),
  event('credential.auth_declined', z.object({
    amountMinor: nonNegativeInteger,
    declinedReason: nonEmptyString,
    merchant: nonEmptyString,
  }).strict()),
  event('credential.retired', z.object({ state: z.literal('retired') }).strict()),
  event('verification.completed', z.object({
    durationSeconds: nonNegativeInteger,
    llmExplanation: verificationExplanation.optional(),
    qualityBp: nonNegativeInteger,
    state: z.literal('verified'),
    ticketsProcessed: nonNegativeInteger,
  }).strict()),
  event('injection.flagged', z.object({
    flags: z.array(z.string()),
    proposalCreated: z.literal(false),
  }).strict()),
  event('agent.eval_progress', z.object({
    completedPercent: nonNegativeInteger,
    gatesPassed: nonNegativeInteger,
    gatesTotal: nonNegativeInteger,
    state: z.literal('evaluating'),
  }).strict()),
  event('agent.activated', z.object({ state: z.literal('active') }).strict()),
  event('agent.frozen', z.object({
    reason: nonEmptyString,
    state: z.literal('frozen'),
  }).strict()),
])

export class InvalidMissionEventError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'InvalidMissionEventError'
  }
}

export function parseMissionEvent(
  value: unknown,
  expectedMissionId: string,
): MissionEvent {
  const parsed = missionEventSchema.safeParse(value)

  if (!parsed.success) {
    throw new InvalidMissionEventError('SSE event failed the public ledger schema')
  }

  if (parsed.data.missionId !== expectedMissionId) {
    throw new InvalidMissionEventError(
      `SSE event mission ${parsed.data.missionId} does not match ${expectedMissionId}`,
    )
  }

  // Zod's optional-property inference permits an explicit `undefined`, while
  // the public readonly union uses exact optional properties. The validated
  // runtime value is the same envelope contract.
  return parsed.data as MissionEvent
}
