import type {
  CostTerm,
  EvidenceClass,
  MissionEvent,
  PoolKey,
  ScoredOffer,
  VerificationExplanation,
} from './timeline'

/** Header projection of the mission mandate + lifecycle status. */
export interface MissionHeader {
  readonly missionId: string | null
  readonly qualityFloorBp: number | null
  readonly status: 'completed' | 'draft' | 'failed' | 'running'
  readonly title: string | null
  readonly totalBudgetMinor: number | null
}

export interface PoolProjection {
  readonly allocatedMinor: number
  readonly name: PoolKey
  readonly releasedMinor: number
  readonly reservedMinor: number
  readonly spentMinor: number
}

interface TournamentRowEvidence {
  readonly evidenceClass: EvidenceClass | null
  readonly name: string
  readonly providerId: string
  readonly qualityBp: number | null
  readonly rawSamples: readonly string[]
}

export type TournamentRow = TournamentRowEvidence & (
  | Readonly<{
      claimedPriceMinor: number
      decision: 'pending'
      priceMinor: null
      riskAdjustedCostMinor: null
      terms: readonly []
    }>
  | Readonly<{
      claimedPriceMinor: number | null
      decision: 'rejected' | 'selected' | 'valid'
      priceMinor: number
      riskAdjustedCostMinor: number | null
      terms: readonly CostTerm[]
    }>
)

export interface OutcomeProjection {
  readonly attackBlockedMinor: number | null
  readonly benchmarkMinor: number | null
  readonly cardState: 'active' | 'retired' | null
  readonly deadlineSeconds: number
  readonly dueDiligenceReturn: Readonly<{
    avoidedMinor: number
    multiple: number
  }> | null
  readonly durationSeconds: number
  readonly purchaseMinor: number | null
  readonly llmExplanation?: VerificationExplanation
  readonly nextValidOffer: Readonly<{
    differenceMinor: number
    name: string
    priceMinor: number
  }> | null
  readonly qualityBp: number
  readonly remainingMinor: number | null
  readonly requiredQualityBp: number
  readonly status: 'completed'
  readonly ticketsProcessed: number
  readonly totalMinor: number | null
}

export function deriveMissionHeader(
  events: readonly MissionEvent[],
): MissionHeader {
  let header: MissionHeader = {
    missionId: null,
    qualityFloorBp: null,
    status: 'draft',
    title: null,
    totalBudgetMinor: null,
  }

  for (const event of events) {
    header = { ...header, missionId: event.missionId }

    if (event.type === 'mission.created') {
      header = {
        ...header,
        qualityFloorBp: event.data.qualityFloorBp,
        title: event.data.title,
        totalBudgetMinor: event.data.totalBudgetMinor,
      }
    } else if (
      event.type === 'mission.started' ||
      event.type === 'mission.completed' ||
      event.type === 'mission.failed'
    ) {
      header = { ...header, status: event.data.status }
    }
  }

  return header
}

export function derivePools(
  events: readonly MissionEvent[],
): readonly PoolProjection[] {
  const pools = new Map<PoolKey, PoolProjection>()

  for (const event of events) {
    if (event.type === 'pool.allocated') {
      const existing = pools.get(event.data.poolKey)
      pools.set(event.data.poolKey, {
        allocatedMinor:
          (existing?.allocatedMinor ?? 0) + event.data.amountMinor,
        name: event.data.poolKey,
        releasedMinor: existing?.releasedMinor ?? 0,
        reservedMinor: existing?.reservedMinor ?? 0,
        spentMinor: existing?.spentMinor ?? 0,
      })
    } else if (event.type === 'pool.reserved') {
      const existing = pools.get(event.data.poolKey)

      if (existing !== undefined) {
        pools.set(event.data.poolKey, {
          ...existing,
          reservedMinor: existing.reservedMinor + event.data.amountMinor,
        })
      }
    } else if (event.type === 'pool.committed') {
      const existing = pools.get(event.data.poolKey)

      if (existing !== undefined) {
        pools.set(event.data.poolKey, {
          ...existing,
          reservedMinor: Math.max(
            0,
            existing.reservedMinor - event.data.amountMinor,
          ),
          spentMinor: existing.spentMinor + event.data.amountMinor,
        })
      }
    } else if (event.type === 'pool.released') {
      const existing = pools.get(event.data.poolKey)

      if (existing !== undefined) {
        pools.set(event.data.poolKey, {
          ...existing,
          releasedMinor: existing.releasedMinor + event.data.amountMinor,
          reservedMinor: Math.max(
            0,
            existing.reservedMinor - event.data.amountMinor,
          ),
        })
      }
    }
  }

  return [...pools.values()]
}

function scoredOffersByProvider(
  events: readonly MissionEvent[],
): ReadonlyMap<string, ScoredOffer> {
  const offers = new Map<string, ScoredOffer>()

  for (const event of events) {
    if (event.type === 'selection.completed') {
      for (const offer of event.data.offers) {
        offers.set(offer.providerId, offer)
      }
    }
  }

  return offers
}

export function deriveTournament(
  events: readonly MissionEvent[],
): readonly TournamentRow[] {
  const rows = new Map<string, TournamentRow>()
  const scored = scoredOffersByProvider(events)

  for (const event of events) {
    if (event.type === 'discovery.provider_found') {
      rows.set(event.data.providerId, {
        claimedPriceMinor: event.data.offerPriceMinor,
        decision: 'pending',
        evidenceClass: null,
        name: event.data.name,
        priceMinor: null,
        providerId: event.data.providerId,
        qualityBp: null,
        rawSamples: [],
        riskAdjustedCostMinor: null,
        terms: [],
      })
    } else if (event.type === 'audition.completed') {
      const row = rows.get(event.data.providerId)

      if (row !== undefined) {
        rows.set(event.data.providerId, {
          ...row,
          evidenceClass: event.data.evidenceClass,
          qualityBp: event.data.qualityBp,
          rawSamples: event.data.rawSamples,
        })
      }
    } else if (event.type === 'audition.rejected') {
      const row = rows.get(event.data.providerId)

      if (row !== undefined) {
        rows.set(event.data.providerId, {
          ...row,
          qualityBp: event.data.qualityBp,
        })
      }
    }
  }

  for (const [providerId, offer] of scored) {
    const row = rows.get(providerId)

    rows.set(providerId, {
      claimedPriceMinor: row?.claimedPriceMinor ?? null,
      decision: offer.decision,
      evidenceClass: row?.evidenceClass ?? null,
      name: row?.name ?? providerId,
      priceMinor: offer.priceMinor,
      providerId,
      qualityBp: row?.qualityBp ?? null,
      rawSamples: row?.rawSamples ?? [],
      riskAdjustedCostMinor: offer.riskAdjustedCostMinor,
      terms: offer.terms,
    })
  }

  return [...rows.values()]
}

export function deriveOutcome(
  events: readonly MissionEvent[],
): OutcomeProjection | null {
  let attackBlockedMinor: number | null = null
  let cardState: OutcomeProjection['cardState'] = null
  let mission: Readonly<{
    deadlineSeconds: number
    requiredQualityBp: number
    totalBudgetMinor: number
  }> | null = null
  let completedTotals: Readonly<{
    totalRemainingMinor: number
    totalSpentMinor: number
  }> | null = null
  let missionCompleted = false
  let verification: Readonly<{
    durationSeconds: number
    llmExplanation?: VerificationExplanation
    qualityBp: number
    ticketsProcessed: number
  }> | null = null

  for (const event of events) {
    if (event.type === 'mission.created') {
      mission = {
        deadlineSeconds: event.data.deadlineSeconds,
        requiredQualityBp: event.data.qualityFloorBp,
        totalBudgetMinor: event.data.totalBudgetMinor,
      }
    } else if (event.type === 'mission.completed') {
      missionCompleted = true

      if (
        event.data.totalRemainingMinor !== undefined &&
        event.data.totalSpentMinor !== undefined
      ) {
        completedTotals = {
          totalRemainingMinor: event.data.totalRemainingMinor,
          totalSpentMinor: event.data.totalSpentMinor,
        }
      }
    } else if (event.type === 'policy.blocked') {
      attackBlockedMinor =
        (attackBlockedMinor ?? 0) + event.data.amountMinor
    } else if (event.type === 'credential.issued') {
      cardState = 'active'
    } else if (event.type === 'credential.retired') {
      cardState = 'retired'
    } else if (event.type === 'verification.completed') {
      verification = {
        durationSeconds: event.data.durationSeconds,
        qualityBp: event.data.qualityBp,
        ticketsProcessed: event.data.ticketsProcessed,
        ...(event.data.llmExplanation === undefined
          ? {}
          : { llmExplanation: event.data.llmExplanation }),
      }
    }
  }

  if (mission === null || verification === null || !missionCompleted) {
    return null
  }

  const tournament = deriveTournament(events)
  const selected = tournament.find(
    (offer): offer is TournamentRow & { readonly decision: 'selected' } =>
      offer.decision === 'selected',
  )
  const nextValid = tournament
    .filter((offer): offer is TournamentRow & { readonly decision: 'valid' } =>
      offer.decision === 'valid',
    )
    .toSorted((left, right) =>
      left.priceMinor - right.priceMinor ||
      left.providerId.localeCompare(right.providerId),
    )[0]
  const nextValidOffer =
    selected === undefined || nextValid === undefined
      ? null
      : {
          differenceMinor:
            nextValid.priceMinor - selected.priceMinor,
          name: nextValid.name,
          priceMinor: nextValid.priceMinor,
        }

  const pools = derivePools(events)
  const benchmark = pools.find((pool) => pool.name === 'benchmark')
  const purchase = pools.find((pool) => pool.name === 'purchase')
  const commits = events.filter(
    (event): event is Extract<MissionEvent, { readonly type: 'pool.committed' }> =>
      event.type === 'pool.committed',
  )
  const settledMinor = events.reduce(
    (total, event) =>
      event.type === 'payment.settled'
        ? total + event.data.amountMinor
        : total,
    0,
  )
  const committedMinor = commits.reduce(
    (total, event) => total + event.data.amountMinor,
    0,
  )
  const commitsAreJournalLinked =
    commits.length > 0 &&
    commits.every((event) => event.proof.journalIds.length > 0)
  let benchmarkMinor: number | null = null
  let purchaseMinor: number | null = null
  let remainingMinor: number | null = null
  let totalMinor: number | null = null

  if (
    completedTotals !== null &&
    benchmark !== undefined &&
    purchase !== undefined &&
    commitsAreJournalLinked &&
    completedTotals.totalSpentMinor === committedMinor &&
    completedTotals.totalSpentMinor === settledMinor &&
    completedTotals.totalSpentMinor + completedTotals.totalRemainingMinor ===
      mission.totalBudgetMinor
  ) {
    benchmarkMinor = benchmark.spentMinor
    purchaseMinor = purchase.spentMinor
    remainingMinor = completedTotals.totalRemainingMinor
    totalMinor = completedTotals.totalSpentMinor
  }
  const dueDiligenceReturn =
    benchmarkMinor === null ||
    benchmarkMinor <= 0 ||
    nextValidOffer === null
      ? null
      : {
          avoidedMinor: nextValidOffer.differenceMinor,
          multiple: Math.floor(
            nextValidOffer.differenceMinor / benchmarkMinor,
          ),
        }

  return {
    ...verification,
    attackBlockedMinor,
    benchmarkMinor,
    cardState,
    deadlineSeconds: mission.deadlineSeconds,
    dueDiligenceReturn,
    purchaseMinor,
    nextValidOffer,
    remainingMinor,
    requiredQualityBp: mission.requiredQualityBp,
    status: 'completed',
    totalMinor,
  }
}
