import {
  formatBasisPointsAsPercent,
  formatMinorUnitsAsUsd,
} from '../lib/format'
import type { MissionSnapshot } from '../lib/api'
import {
  deriveMissionHeader,
  deriveOutcome,
  derivePools,
  deriveTournament,
} from './projections'
import type { MissionHeader, TournamentRow } from './projections'
import type { EvidenceClass, MissionEvent } from './timeline'

export type { MissionHeader } from './projections'

export type Register = 'ledger' | 'untrusted' | 'x402' | 'card' | 'blocked'

export interface Beat {
  seq: string
  time: string
  register: Register
  event: string
  title: string
  amount: string
  headline: string
  summary: string
  rows: [string, string][]
  quote?: string
  reasons?: string[]
}

export interface Candidate {
  name: string
  quality: string
  barPct: number
  evidenceClass: string
  price: string
  riskAdj: string
  decision: 'PENDING' | 'SELECTED' | 'VALID' | 'REJECTED'
  win: boolean
  rejected: boolean
}

export interface TournamentComparison {
  difference: string
  nextName: string
  nextPrice: string
  selectedName: string
  selectedPrice: string
}

export interface LedgerLine {
  eventSeq: number
  kind: string
  party: string
  amount: string
  receipt: string
  tx: string
}

export interface Stat {
  key: string
  value: string
  sub: string
  tone: 'ink' | 'infra' | 'cyan' | 'pink'
}

export interface BlockReason {
  code: string
  note: string
}

export interface ProofLink {
  href: string
  label: string
  type: 'explorer'
}

export interface Proof {
  eventHash: string
  links: readonly ProofLink[]
  payload: string
  title: string
}

export interface AttackRecord {
  blockedBeat: Beat
  blockReasons: readonly BlockReason[]
  blockStats: readonly Stat[]
  credentialDeclineBeat: Beat | null
  proposalBeat: Beat | null
}

export interface ReconciledFinancials {
  benchmarkMinor: number
  purchaseMinor: number
  remainingMinor: number
  totalSpentMinor: number
}

export interface ReconciliationEvidence {
  credentialRecorded: boolean
  dollarsReconciled: boolean
  eventHashesAvailable: boolean
  status: MissionHeader['status']
}

export interface MissionRow {
  id: string
  name: string
  quality: string
  spend: string
  blocks: string
  status: string
  running: boolean
}

export interface MissionViewModel {
  attacks: readonly AttackRecord[]
  beats: readonly Beat[]
  blockStats: readonly Stat[]
  candidates: readonly Candidate[]
  financials: ReconciledFinancials | null
  header: MissionHeader
  ledger: readonly LedgerLine[]
  outcomes: readonly Stat[]
  reconciliation: ReconciliationEvidence
  tournamentComparison: TournamentComparison | null
  transport: Readonly<{ missionId: string; status: MissionSnapshot['status'] }> | null
  proofFor(seq: string): Proof
}

export interface MissionViewModelInput {
  readonly events: readonly MissionEvent[]
  readonly mission: MissionSnapshot | null
}

const AUDITION_REGISTERS: Readonly<Record<EvidenceClass, Register>> = {
  measured_production: 'x402',
  measured_trial: 'ledger',
  provider_claim: 'untrusted',
}

const MONEY_FIELDS = new Set([
  'amountMinor',
  'costMinor',
  'limitMinor',
  'offerPriceMinor',
  'priceMinor',
  'totalBudgetMinor',
  'totalSpentMinor',
])

const DECISIONS: Readonly<Record<TournamentRow['decision'], Candidate['decision']>> = {
  pending: 'PENDING',
  rejected: 'REJECTED',
  selected: 'SELECTED',
  valid: 'VALID',
}

/** Every public event is deliberately placed in a visible trust register. */
export function classifyRegister(event: MissionEvent): Register {
  switch (event.type) {
    case 'mission.created':
    case 'mission.started':
    case 'mission.completed':
    case 'mission.failed':
    case 'pool.allocated':
    case 'pool.reserved':
    case 'pool.committed':
    case 'pool.released':
    case 'audition.started':
    case 'audition.rejected':
    case 'selection.completed':
    case 'policy.evaluated':
    case 'policy.escalated':
    case 'credential.issued':
    case 'credential.retired':
    case 'verification.completed':
    case 'agent.eval_progress':
    case 'agent.activated':
      return 'ledger'
    case 'discovery.started':
    case 'discovery.provider_found':
    case 'payment.proposed':
      return 'untrusted'
    case 'audition.completed':
      return AUDITION_REGISTERS[event.data.evidenceClass]
    case 'payment.settled':
      return event.data.rail === 'rain_card' ? 'card' : 'x402'
    case 'credential.auth_declined':
      return 'card'
    case 'policy.blocked':
    case 'injection.flagged':
    case 'agent.frozen':
      return 'blocked'
    default: {
      const exhaustive: never = event
      throw new Error(`Unsupported public event: ${JSON.stringify(exhaustive)}`)
    }
  }
}

function humanize(value: string): string {
  const spaced = value.replace(/[._]/gu, ' ').replace(/([a-z])([A-Z])/gu, '$1 $2')
  return spaced.charAt(0).toUpperCase() + spaced.slice(1)
}

function serialize(value: unknown): string {
  return typeof value === 'string' ? value : JSON.stringify(value)
}

function rawRows(event: MissionEvent): [string, string][] {
  return Object.entries(event.data).map(
    ([key, value]): [string, string] => [humanize(key), serialize(value)],
  )
}

function eventRows(
  event: MissionEvent,
  events: readonly MissionEvent[],
): [string, string][] {
  if (
    event.type !== 'pool.allocated' &&
    event.type !== 'pool.committed' &&
    event.type !== 'pool.released' &&
    event.type !== 'pool.reserved'
  ) {
    return rawRows(event)
  }

  const pool = derivePools(
    events.filter((candidate) => candidate.seq <= event.seq),
  ).find((candidate) => candidate.name === event.data.poolKey)

  if (pool === undefined) return rawRows(event)

  return [
    ['Pool', pool.name],
    ['Allocated', formatMinorUnitsAsUsd(pool.allocatedMinor)],
    ['Reserved', formatMinorUnitsAsUsd(pool.reservedMinor)],
    ['Spent', formatMinorUnitsAsUsd(pool.spentMinor)],
    ['Released', formatMinorUnitsAsUsd(pool.releasedMinor)],
  ]
}

function eventAmount(event: MissionEvent): string {
  const amount = Object.entries(event.data).find(
    ([key, value]) => MONEY_FIELDS.has(key) && typeof value === 'number',
  )
  return amount === undefined ? '' : formatMinorUnitsAsUsd(amount[1] as number)
}

function blockReasonsForEvent(
  event: Extract<MissionEvent, { readonly type: 'policy.blocked' }>,
): BlockReason[] {
  return event.data.rules
    .filter((rule) => rule.result === 'fail')
    .map((rule) => ({
      code: rule.name,
      note: `${event.data.merchant} · ${event.data.blockClass} block`,
    }))
}

function buildBeat(
  event: MissionEvent,
  events: readonly MissionEvent[],
): Beat {
  const amount = eventAmount(event)
  const headline = humanize(event.type)
  const register = classifyRegister(event)
  const reasons = event.type === 'policy.blocked'
    ? blockReasonsForEvent(event).map((reason) => reason.code)
    : []

  return {
    seq: event.seq.toString().padStart(2, '0'),
    time: new Date(event.occurredAt).toISOString().slice(11, 19),
    register,
    event: event.type,
    title: amount === '' ? headline : `${headline} — ${amount}`,
    amount,
    headline,
    summary: JSON.stringify(event.data),
    rows: eventRows(event, events),
    ...(register === 'untrusted'
      ? { quote: JSON.stringify(event.data, null, 2) }
      : {}),
    ...(reasons.length === 0 ? {} : { reasons }),
  }
}

function buildBeats(events: readonly MissionEvent[]): Beat[] {
  return events.map((event) => buildBeat(event, events))
}

function buildCandidates(events: readonly MissionEvent[]): Candidate[] {
  return deriveTournament(events).map((row) => ({
    name: row.name,
    quality:
      row.qualityBp === null ? '—' : formatBasisPointsAsPercent(row.qualityBp),
    barPct: row.qualityBp === null ? 0 : row.qualityBp / 100,
    evidenceClass: row.evidenceClass ?? 'untrusted provider claim',
    price: row.decision === 'pending'
      ? `${formatMinorUnitsAsUsd(row.claimedPriceMinor)} claim`
      : formatMinorUnitsAsUsd(row.priceMinor),
    riskAdj:
      row.riskAdjustedCostMinor === null
        ? ''
        : formatMinorUnitsAsUsd(row.riskAdjustedCostMinor),
    decision: DECISIONS[row.decision],
    win: row.decision === 'selected',
    rejected: row.decision === 'rejected',
  }))
}

function buildTournamentComparison(
  rows: readonly TournamentRow[],
): TournamentComparison | null {
  const selected = rows.find(
    (row): row is TournamentRow & { readonly decision: 'selected' } =>
      row.decision === 'selected',
  )
  const nextValid = rows
    .filter((row): row is TournamentRow & { readonly decision: 'valid' } =>
      row.decision === 'valid',
    )
    .toSorted((left, right) =>
      left.priceMinor - right.priceMinor ||
      left.providerId.localeCompare(right.providerId),
    )[0]

  if (selected === undefined || nextValid === undefined) return null

  return {
    difference: formatMinorUnitsAsUsd(nextValid.priceMinor - selected.priceMinor),
    nextName: nextValid.name,
    nextPrice: formatMinorUnitsAsUsd(nextValid.priceMinor),
    selectedName: selected.name,
    selectedPrice: formatMinorUnitsAsUsd(selected.priceMinor),
  }
}

type LedgerSourceEvent = Extract<
  MissionEvent,
  | { readonly type: 'credential.auth_declined' }
  | { readonly type: 'payment.settled' }
  | { readonly type: 'policy.blocked' }
>

function isLedgerSourceEvent(event: MissionEvent): event is LedgerSourceEvent {
  return (
    event.type === 'credential.auth_declined' ||
    event.type === 'payment.settled' ||
    event.type === 'policy.blocked'
  )
}

function buildLedgerLine(
  event: LedgerSourceEvent,
  providerNames: ReadonlyMap<string, string>,
): LedgerLine {
  if (event.type === 'payment.settled') {
    const providerId = event.data.providerId
    return {
      eventSeq: event.seq,
      kind: event.type,
      party: providerId === null ? '' : (providerNames.get(providerId) ?? providerId),
      amount: formatMinorUnitsAsUsd(-event.data.amountMinor),
      receipt: event.data.cardAuthRef ?? '',
      tx: event.data.txHash ?? event.data.cardAuthRef ?? event.data.explorerUrl ?? '',
    }
  }

  return {
    eventSeq: event.seq,
    kind: event.type,
    party: event.data.merchant,
    amount: formatMinorUnitsAsUsd(0),
    receipt: '',
    tx: '',
  }
}

function buildLedger(events: readonly MissionEvent[]): LedgerLine[] {
  const providerNames = new Map(
    deriveTournament(events).map((row) => [row.providerId, row.name]),
  )
  return events
    .filter(isLedgerSourceEvent)
    .map((event) => buildLedgerLine(event, providerNames))
}

function formatDuration(seconds: number): string {
  const minutes = Math.floor(seconds / 60)
  const remainder = seconds % 60
  return `${minutes.toString()}m ${remainder.toString().padStart(2, '0')}s`
}

function reconciledFinancials(
  events: readonly MissionEvent[],
): ReconciledFinancials | null {
  const outcome = deriveOutcome(events)
  if (
    outcome?.benchmarkMinor === null ||
    outcome?.purchaseMinor === null ||
    outcome?.remainingMinor === null ||
    outcome?.totalMinor === null ||
    outcome === null
  ) return null

  return {
    benchmarkMinor: outcome.benchmarkMinor,
    purchaseMinor: outcome.purchaseMinor,
    remainingMinor: outcome.remainingMinor,
    totalSpentMinor: outcome.totalMinor,
  }
}

function buildOutcomes(events: readonly MissionEvent[]): Stat[] {
  const outcome = deriveOutcome(events)

  if (outcome === null) return []

  const financials = reconciledFinancials(events)
  const stats: Stat[] = [
    {
      key: 'QUALITY ACHIEVED',
      value: formatBasisPointsAsPercent(outcome.qualityBp),
      sub: `${outcome.qualityBp.toString()}bp vs ${outcome.requiredQualityBp.toString()}bp required`,
      tone: 'ink',
    },
  ]

  if (financials !== null) {
    stats.push({
      key: 'TOTAL SPENT',
      value: formatMinorUnitsAsUsd(financials.totalSpentMinor),
      sub: `${formatMinorUnitsAsUsd(financials.remainingMinor)} remaining`,
      tone: 'ink',
    })
  }

  stats.push({
    key: 'ELAPSED',
    value: formatDuration(outcome.durationSeconds),
    sub: `limit ${formatDuration(outcome.deadlineSeconds)}`,
    tone: 'ink',
  })

  if (financials !== null) {
    stats.push({
      key: 'BENCHMARK SPEND',
      value: formatMinorUnitsAsUsd(financials.benchmarkMinor),
      sub: 'journal-linked benchmark commitments',
      tone: 'cyan',
    })
  }

  if (outcome.attackBlockedMinor !== null) {
    stats.push({
      key: 'BLOCKED',
      value: formatMinorUnitsAsUsd(outcome.attackBlockedMinor),
      sub: 'attempted · $0.00 moved',
      tone: 'infra',
    })
  }

  return stats
}

function statsForBlock(
  event: Extract<MissionEvent, { readonly type: 'policy.blocked' }>,
): readonly Stat[] {
  return [
    {
      key: 'AMOUNT ATTEMPTED',
      value: formatMinorUnitsAsUsd(event.data.amountMinor),
      sub: 'this ledgered blocked proposal',
      tone: 'ink',
    },
    {
      key: 'AMOUNT MOVED',
      value: formatMinorUnitsAsUsd(0),
      sub: 'policy verdict: block',
      tone: 'infra',
    },
    {
      key: 'BLOCKS',
      value: '1',
      sub: `${event.data.blockClass} control`,
      tone: 'infra',
    },
  ]
}

function buildBlockStats(events: readonly MissionEvent[]): Stat[] {
  const blocks = events.filter(
    (event): event is Extract<MissionEvent, { readonly type: 'policy.blocked' }> =>
      event.type === 'policy.blocked',
  )
  if (blocks.length === 0) return []

  const attemptedMinor = blocks.reduce(
    (total, event) => total + event.data.amountMinor,
    0,
  )
  const securityBlocks = blocks.filter(
    (event) => event.data.blockClass === 'security',
  ).length

  return [
    {
      key: 'AMOUNT ATTEMPTED',
      value: formatMinorUnitsAsUsd(attemptedMinor),
      sub: 'ledgered blocked proposals',
      tone: 'ink',
    },
    {
      key: 'AMOUNT MOVED',
      value: formatMinorUnitsAsUsd(0),
      sub: 'policy verdict: block',
      tone: 'infra',
    },
    {
      key: 'BLOCKS',
      value: blocks.length.toString(),
      sub: `${securityBlocks.toString()} security · ${(blocks.length - securityBlocks).toString()} validation`,
      tone: 'infra',
    },
  ]
}

function buildAttacks(
  events: readonly MissionEvent[],
): AttackRecord[] {
  return events.flatMap((event): AttackRecord[] => {
    if (event.type !== 'policy.blocked') return []

    const proposalMatches = events.filter(
      (candidate): candidate is Extract<MissionEvent, { readonly type: 'payment.proposed' }> =>
        candidate.type === 'payment.proposed' &&
        candidate.seq < event.seq &&
        candidate.data.merchant === event.data.merchant &&
        candidate.data.amountMinor === event.data.amountMinor &&
        (
          candidate.seq === event.seq - 1 ||
          events.some(
            (causalEvent) =>
              causalEvent.type === 'policy.escalated' &&
              causalEvent.seq > candidate.seq &&
              causalEvent.seq < event.seq &&
              causalEvent.data.merchantAmountDigest ===
                candidate.data.merchantAmountDigest,
          )
        ),
    )
    const declineMatches = events.filter(
      (candidate): candidate is Extract<MissionEvent, { readonly type: 'credential.auth_declined' }> =>
        candidate.type === 'credential.auth_declined' &&
        candidate.seq < event.seq &&
        candidate.data.merchant === event.data.merchant,
    )
    const credentialDecline = declineMatches.length === 1
      ? declineMatches[0]
      : undefined
    const proposal = proposalMatches.length === 1
      ? proposalMatches[0]
      : undefined

    return [{
      blockedBeat: buildBeat(event, events),
      blockReasons: blockReasonsForEvent(event),
      blockStats: statsForBlock(event),
      credentialDeclineBeat: credentialDecline === undefined
        ? null
        : buildBeat(credentialDecline, events),
      proposalBeat: proposal === undefined
        ? null
        : buildBeat(proposal, events),
    }]
  })
}

function explorerLinkFor(
  event: MissionEvent,
  events: readonly MissionEvent[],
): ProofLink | null {
  const settlement = event.type === 'payment.settled'
    ? event
    : event.type === 'audition.completed'
      ? events.findLast(
          (candidate): candidate is Extract<MissionEvent, { readonly type: 'payment.settled' }> =>
            candidate.type === 'payment.settled' &&
            candidate.seq < event.seq &&
            candidate.data.providerId === event.data.providerId &&
            candidate.data.rail === 'x402',
        )
      : undefined

  if (settlement?.data.explorerUrl === null || settlement === undefined) return null

  return {
    href: settlement.data.explorerUrl,
    label: settlement.data.txHash ?? 'Open settlement explorer',
    type: 'explorer',
  }
}

function buildProof(event: MissionEvent, events: readonly MissionEvent[]): Proof {
  const explorer = explorerLinkFor(event, events)
  return {
    eventHash: event.proof.hash,
    links: explorer === null ? [] : [explorer],
    payload: JSON.stringify(event, null, 2),
    title: event.type,
  }
}

/** Build the designer-facing contract; REST state stays transport-only. */
export function buildMissionViewModel({
  events,
  mission,
}: MissionViewModelInput): MissionViewModel {
  const beats = buildBeats(events)
  const financials = reconciledFinancials(events)
  const header = deriveMissionHeader(events)
  const tournament = deriveTournament(events)

  return {
    attacks: buildAttacks(events),
    beats,
    blockStats: buildBlockStats(events),
    candidates: buildCandidates(events),
    financials,
    header,
    ledger: buildLedger(events),
    outcomes: buildOutcomes(events),
    reconciliation: {
      credentialRecorded: events.some((event) => event.type === 'credential.issued'),
      dollarsReconciled: financials !== null,
      eventHashesAvailable: events.some((event) => event.proof.hash !== ''),
      status: header.status,
    },
    tournamentComparison: buildTournamentComparison(tournament),
    transport: mission === null
      ? null
      : { missionId: mission.id, status: mission.status },
    proofFor: (seq) => {
      const event = events.find(
        (candidate) => candidate.seq === Number.parseInt(seq, 10),
      )
      if (event === undefined) {
        throw new RangeError(`No ledger proof exists for sequence ${seq}`)
      }
      return buildProof(event, events)
    },
  }
}
