import { describe, expect, it } from 'vitest'

import { envelope } from '../test/events'
import {
  deriveMissionHeader,
  deriveOutcome,
  derivePools,
  deriveTournament,
} from './projections'
import type { MissionEvent } from './timeline'

const missionCreated: MissionEvent = {
  ...envelope(1),
  data: {
    deadlineSeconds: 300,
    objective: 'process_support_ticket_batch',
    qualityFloorBp: 9_500,
    title: 'Process multilingual support tickets',
    totalBudgetMinor: 2_000,
  },
  type: 'mission.created',
}

const providerFound: MissionEvent = {
  ...envelope(2),
  data: {
    name: 'LegacyBatch',
    offerPriceMinor: 1_200,
    providerId: 'legacy-batch',
    rail: 'rain_card',
  },
  type: 'discovery.provider_found',
}

const auditionCompleted: MissionEvent = {
  ...envelope(3),
  data: {
    costMinor: 5,
    evidenceClass: 'measured_trial',
    latencyMs: 800,
    providerId: 'legacy-batch',
    qualityBp: 9_600,
    rawSamples: ['ticket_041 → billing'],
  },
  type: 'audition.completed',
}

const selectionCompleted: MissionEvent = {
  ...envelope(4),
  data: {
    offers: [
      {
        decision: 'selected',
        priceMinor: 1_200,
        providerId: 'legacy-batch',
        riskAdjustedCostMinor: 1_230,
        terms: [
          {
            amountMinor: 10,
            name: 'Trial drift',
            provenance: 'cold_start_default',
          },
        ],
      },
      {
        decision: 'rejected',
        priceMinor: 400,
        providerId: 'unknown-provider',
        riskAdjustedCostMinor: null,
        terms: [],
      },
    ],
    scoringPolicyHash: 'sha256:policy',
    scoringPolicyVersion: 'v1.3',
    selectedProviderId: 'legacy-batch',
  },
  type: 'selection.completed',
}

const verificationCompleted: MissionEvent = {
  ...envelope(9),
  data: {
    durationSeconds: 161,
    qualityBp: 9_640,
    state: 'verified',
    ticketsProcessed: 1_000,
  },
  type: 'verification.completed',
}

const missionCompleted: MissionEvent = {
  ...envelope(10),
  data: {
    status: 'completed',
    totalRemainingMinor: 795,
    totalSpentMinor: 1_205,
  },
  type: 'mission.completed',
}

describe('deriveMissionHeader', () => {
  it('starts as a draft with no mandate facts', () => {
    expect(deriveMissionHeader([])).toEqual({
      missionId: null,
      qualityFloorBp: null,
      status: 'draft',
      title: null,
      totalBudgetMinor: null,
    })
  })

  it('projects mandate facts and follows lifecycle status transitions', () => {
    const running = deriveMissionHeader([
      missionCreated,
      { ...envelope(2), data: { status: 'running' }, type: 'mission.started' },
      providerFound,
    ])
    expect(running).toEqual({
      missionId: 'mission-demo',
      qualityFloorBp: 9_500,
      status: 'running',
      title: 'Process multilingual support tickets',
      totalBudgetMinor: 2_000,
    })

    const failed = deriveMissionHeader([
      missionCreated,
      {
        ...envelope(2),
        data: { reason: 'deadline_exceeded', status: 'failed' },
        type: 'mission.failed',
      },
    ])
    expect(failed.status).toBe('failed')
  })
})

describe('derivePools', () => {
  it('consumes allocation, reservation, commitment, and release transitions', () => {
    const pools = derivePools([
      {
        ...envelope(1),
        data: { amountMinor: 100, poolKey: 'benchmark' },
        type: 'pool.allocated',
      },
      {
        ...envelope(2),
        data: { amountMinor: 50, poolKey: 'benchmark' },
        type: 'pool.allocated',
      },
      {
        ...envelope(3),
        data: { amountMinor: 30, poolKey: 'benchmark' },
        type: 'pool.reserved',
      },
      {
        ...envelope(4),
        data: { amountMinor: 7, poolKey: 'benchmark' },
        type: 'pool.committed',
      },
      {
        ...envelope(5),
        data: { amountMinor: 10, poolKey: 'benchmark' },
        type: 'pool.released',
      },
      missionCreated,
    ])

    expect(pools).toEqual([
      {
        allocatedMinor: 150,
        name: 'benchmark',
        releasedMinor: 10,
        reservedMinor: 13,
        spentMinor: 7,
      },
    ])
  })

  it('ignores commits and reservations for never-allocated pools', () => {
    const pools = derivePools([
      {
        ...envelope(1),
        data: { amountMinor: 7, poolKey: 'benchmark' },
        type: 'pool.committed',
      },
      {
        ...envelope(2),
        data: { amountMinor: 7, poolKey: 'purchase' },
        type: 'pool.reserved',
      },
      {
        ...envelope(3),
        data: { amountMinor: 7, poolKey: 'purchase' },
        type: 'pool.released',
      },
    ])

    expect(pools).toEqual([])
  })
})

describe('deriveTournament', () => {
  it('builds rows from discovery, enriches from auditions, scores from selection', () => {
    const rows = deriveTournament([
      providerFound,
      auditionCompleted,
      selectionCompleted,
    ])

    expect(rows).toEqual([
      {
        claimedPriceMinor: 1_200,
        decision: 'selected',
        evidenceClass: 'measured_trial',
        name: 'LegacyBatch',
        priceMinor: 1_200,
        providerId: 'legacy-batch',
        qualityBp: 9_600,
        rawSamples: ['ticket_041 → billing'],
        riskAdjustedCostMinor: 1_230,
        terms: [
          {
            amountMinor: 10,
            name: 'Trial drift',
            provenance: 'cold_start_default',
          },
        ],
      },
      {
        claimedPriceMinor: null,
        decision: 'rejected',
        evidenceClass: null,
        name: 'unknown-provider',
        priceMinor: 400,
        providerId: 'unknown-provider',
        qualityBp: null,
        rawSamples: [],
        riskAdjustedCostMinor: null,
        terms: [],
      },
    ])
  })

  it('marks floor rejections and drops audition data for unknown providers', () => {
    const rows = deriveTournament([
      providerFound,
      {
        ...envelope(3),
        data: {
          minimumQualityBp: 9_500,
          providerId: 'legacy-batch',
          qualityBp: 8_900,
        },
        type: 'audition.rejected',
      },
      {
        ...envelope(4),
        data: {
          costMinor: 2,
          evidenceClass: 'measured_production',
          latencyMs: 210,
          providerId: 'never-discovered',
          qualityBp: 8_900,
          rawSamples: [],
        },
        type: 'audition.completed',
      },
      {
        ...envelope(5),
        data: {
          minimumQualityBp: 9_500,
          providerId: 'never-discovered',
          qualityBp: 8_900,
        },
        type: 'audition.rejected',
      },
    ])

    expect(rows).toHaveLength(1)
    expect(rows[0]?.decision).toBe('pending')
    expect(rows[0]?.qualityBp).toBe(8_900)
  })

  it('keeps discovery prices untrusted until selection and uses selection prices', () => {
    expect(deriveTournament([providerFound])[0]).toMatchObject({
      claimedPriceMinor: 1_200,
      decision: 'pending',
      priceMinor: null,
    })
    const rescored: MissionEvent = {
      ...selectionCompleted,
      data: {
        ...selectionCompleted.data,
        offers: [{
          decision: 'selected',
          priceMinor: 1_100,
          providerId: 'legacy-batch',
          riskAdjustedCostMinor: 1_100,
          terms: [],
        }],
      },
    }
    expect(deriveTournament([providerFound, rescored])[0]).toMatchObject({
      claimedPriceMinor: 1_200,
      priceMinor: 1_100,
    })
  })
})

describe('deriveOutcome', () => {
  it('is null until mandate, verification, and mission completion are ledgered', () => {
    expect(deriveOutcome([missionCreated])).toBeNull()
    expect(deriveOutcome([verificationCompleted, missionCompleted])).toBeNull()
    expect(deriveOutcome([missionCreated, verificationCompleted])).toBeNull()
  })

  it('preserves an optional LLM explanation without changing graded fields', () => {
    const explanation = {
      anomalies: [] as const,
      failureCategories: [] as const,
      flags: [] as const,
      promptVersion: 'live-eval-outcome-verifier-v2',
      role: 'outcome_verifier' as const,
      source: 'llm_explanation' as const,
      systemFingerprint: 'fp-live',
      verification: {
        computedQualityBp: 9_640,
        elapsedMs: 161_000,
        targetQualityBp: 9_500,
        verdict: 'pass' as const,
      },
    }
    const outcome = deriveOutcome([
      missionCreated,
      {
        ...verificationCompleted,
        data: { ...verificationCompleted.data, llmExplanation: explanation },
      },
      missionCompleted,
    ])

    expect(outcome?.qualityBp).toBe(9_640)
    expect(outcome?.llmExplanation).toEqual(explanation)
  })

  it('aggregates spend, attack, and verification into the outcome card', () => {
    const outcome = deriveOutcome([
      missionCreated,
      auditionCompleted,
      {
        ...envelope(4),
        data: { amountMinor: 100, poolKey: 'benchmark' },
        type: 'pool.allocated',
      },
      {
        ...envelope(5),
        data: { amountMinor: 1_800, poolKey: 'purchase' },
        type: 'pool.allocated',
      },
      {
        ...envelope(6),
        data: { amountMinor: 100, poolKey: 'contingency' },
        type: 'pool.allocated',
      },
      {
        ...envelope(7, { journalIds: [1] }),
        data: { amountMinor: 5, poolKey: 'benchmark' },
        type: 'pool.committed',
      },
      {
        ...envelope(8),
        data: { amountMinor: 1_200, poolKey: 'purchase' },
        type: 'pool.reserved',
      },
      {
        ...envelope(9, { journalIds: [2] }),
        data: { amountMinor: 1_200, poolKey: 'purchase' },
        type: 'pool.committed',
      },
      {
        ...envelope(10),
        data: {
          amountMinor: 5,
          cardAuthRef: null,
          explorerUrl: 'https://testnet.monadexplorer.com/tx/0xaud',
          providerId: 'budgetflow',
          rail: 'x402',
          state: 'settled',
          txHash: '0xaud',
        },
        type: 'payment.settled',
      },
      {
        ...envelope(11),
        data: {
          amountMinor: 1_200,
          cardAuthRef: 'auth_1',
          explorerUrl: null,
          providerId: 'legacy-batch',
          rail: 'rain_card',
          state: 'settled',
          txHash: null,
        },
        type: 'payment.settled',
      },
      {
        ...envelope(12),
        data: {
          amountMinor: 500,
          blockClass: 'security',
          merchant: 'GiftCardHub',
          rules: [{ name: 'merchant_allowlisted', result: 'fail' }],
          verdict: 'block',
        },
        type: 'policy.blocked',
      },
      verificationCompleted,
      missionCompleted,
    ])

    expect(outcome).toEqual({
      attackBlockedMinor: 500,
      benchmarkMinor: 5,
      cardState: null,
      deadlineSeconds: 300,
      dueDiligenceReturn: null,
      durationSeconds: 161,
      nextValidOffer: null,
      purchaseMinor: 1_200,
      qualityBp: 9_640,
      remainingMinor: 795,
      requiredQualityBp: 9_500,
      status: 'completed',
      ticketsProcessed: 1_000,
      totalMinor: 1_205,
    })
  })

  it('derives the next valid price spread and retired credential proof', () => {
    const outcome = deriveOutcome([
      missionCreated,
      providerFound,
      {
        ...envelope(3),
        data: {
          name: 'ExactFlow',
          offerPriceMinor: 1_800,
          providerId: 'exactflow',
          rail: 'x402',
        },
        type: 'discovery.provider_found',
      },
      {
        ...selectionCompleted,
        data: {
          ...selectionCompleted.data,
          offers: [
            ...selectionCompleted.data.offers,
            {
              decision: 'valid',
              priceMinor: 1_800,
              providerId: 'exactflow',
              riskAdjustedCostMinor: 1_844,
              terms: [],
            },
          ],
        },
      },
      {
        ...envelope(7),
        data: { amountMinor: 100, poolKey: 'benchmark' },
        type: 'pool.allocated',
      },
      {
        ...envelope(8, { journalIds: [1] }),
        data: { amountMinor: 7, poolKey: 'benchmark' },
        type: 'pool.committed',
      },
      {
        ...envelope(8),
        data: { amountMinor: 1_800, poolKey: 'purchase' },
        type: 'pool.allocated',
      },
      {
        ...envelope(8, { journalIds: [2] }),
        data: { amountMinor: 1_200, poolKey: 'purchase' },
        type: 'pool.committed',
      },
      {
        ...envelope(8),
        data: {
          amountMinor: 7,
          cardAuthRef: null,
          explorerUrl: 'https://testnet.monadexplorer.com/tx/0xbench',
          providerId: 'exactflow',
          rail: 'x402',
          state: 'settled',
          txHash: '0xbench',
        },
        type: 'payment.settled',
      },
      {
        ...envelope(8),
        data: {
          amountMinor: 1_200,
          cardAuthRef: 'auth_1',
          explorerUrl: null,
          providerId: 'legacy-batch',
          rail: 'rain_card',
          state: 'settled',
          txHash: null,
        },
        type: 'payment.settled',
      },
      {
        ...envelope(8),
        data: {
          expiresAt: '2026-08-08T12:05:00Z',
          limitMinor: 1_200,
          merchantLock: 'LegacyBatch Inc',
          state: 'active',
        },
        type: 'credential.issued',
      },
      { ...envelope(8), data: { state: 'retired' }, type: 'credential.retired' },
      verificationCompleted,
      {
        ...missionCompleted,
        data: {
          ...missionCompleted.data,
          totalRemainingMinor: 793,
          totalSpentMinor: 1_207,
        },
      },
    ])

    expect(outcome?.nextValidOffer).toEqual({
      differenceMinor: 600,
      name: 'ExactFlow',
      priceMinor: 1_800,
    })
    expect(outcome?.cardState).toBe('retired')
    expect(outcome?.dueDiligenceReturn).toEqual({
      avoidedMinor: 600,
      multiple: 85,
    })
  })

  it('projects active credentials while hiding financial claims without a purchase commit', () => {
    const outcome = deriveOutcome([
      missionCreated,
      {
        ...envelope(8),
        data: {
          expiresAt: '2026-08-08T12:05:00Z',
          limitMinor: 1_200,
          merchantLock: 'LegacyBatch Inc',
          state: 'active',
        },
        type: 'credential.issued',
      },
      verificationCompleted,
      missionCompleted,
    ])

    expect(outcome?.cardState).toBe('active')
    expect(outcome?.totalMinor).toBeNull()
    expect(outcome?.remainingMinor).toBeNull()
    expect(outcome?.dueDiligenceReturn).toBeNull()
  })

  it('does not invent audition spend when the purchase pool has no commit', () => {
    const outcome = deriveOutcome([
      missionCreated,
      {
        ...envelope(2),
        data: { amountMinor: 1_800, poolKey: 'purchase' },
        type: 'pool.allocated',
      },
      verificationCompleted,
      missionCompleted,
    ])

    expect(outcome?.benchmarkMinor).toBeNull()
    expect(outcome?.purchaseMinor).toBeNull()
    expect(outcome?.dueDiligenceReturn).toBeNull()
  })

  it('fails financial claims closed when either completed total is absent', () => {
    const withoutRemaining = deriveOutcome([
      missionCreated,
      verificationCompleted,
      {
        ...missionCompleted,
        data: { status: 'completed', totalSpentMinor: 1_205 },
      },
    ])
    const withoutSpent = deriveOutcome([
      missionCreated,
      verificationCompleted,
      {
        ...missionCompleted,
        data: { status: 'completed', totalRemainingMinor: 795 },
      },
    ])

    expect(withoutRemaining?.totalMinor).toBeNull()
    expect(withoutSpent?.remainingMinor).toBeNull()
  })

  it('fails financial claims closed when completed spend is below the purchase commit', () => {
    const outcome = deriveOutcome([
      missionCreated,
      {
        ...envelope(2),
        data: { amountMinor: 1_200, poolKey: 'purchase' },
        type: 'pool.allocated',
      },
      {
        ...envelope(3),
        data: { amountMinor: 1_200, poolKey: 'purchase' },
        type: 'pool.committed',
      },
      verificationCompleted,
      {
        ...missionCompleted,
        data: {
          status: 'completed',
          totalRemainingMinor: 1_000,
          totalSpentMinor: 1_000,
        },
      },
    ])

    expect(outcome?.totalMinor).toBeNull()
    expect(outcome?.benchmarkMinor).toBeNull()
  })
})
