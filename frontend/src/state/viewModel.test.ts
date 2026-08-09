import { describe, expect, it } from 'vitest'

import type { MissionSnapshot } from '../lib/api'
import { DEMO_MISSION_EVENTS, withoutAttackBeats } from './demoEvents'
import type { MissionEvent } from './timeline'
import {
  buildMissionViewModel,
  classifyRegister,
  type MissionViewModel,
} from './viewModel'

const FIXTURE_MISSION: MissionSnapshot = {
  attackSimulationEnabled: true,
  id: 'mission-demo',
  minimumQualityBp: 9_500,
  objective: 'process_support_ticket_batch',
  status: 'completed',
  totalBudgetMinor: 2_000,
}

function eventOf<TType extends MissionEvent['type']>(
  type: TType,
  occurrence = 0,
): Extract<MissionEvent, { readonly type: TType }> {
  const event = DEMO_MISSION_EVENTS.filter(
    (candidate) => candidate.type === type,
  )[occurrence]

  if (event === undefined) {
    throw new Error(`Fixture event ${type} at occurrence ${occurrence.toString()} is missing`)
  }

  return event as Extract<MissionEvent, { readonly type: TType }>
}

function fixtureModel(
  events: readonly MissionEvent[] = DEMO_MISSION_EVENTS,
  mission: MissionSnapshot | null = FIXTURE_MISSION,
): MissionViewModel {
  return buildMissionViewModel({ events, mission })
}

describe('classifyRegister', () => {
  it('keeps claims separate from authoritative ledger and rail records', () => {
    expect(classifyRegister(eventOf('mission.created'))).toBe('ledger')
    expect(classifyRegister(eventOf('pool.allocated'))).toBe('ledger')
    expect(classifyRegister(eventOf('selection.completed'))).toBe('ledger')
    expect(classifyRegister(eventOf('verification.completed'))).toBe('ledger')
    expect(classifyRegister(eventOf('credential.issued'))).toBe('ledger')
    expect(classifyRegister(eventOf('discovery.provider_found'))).toBe('untrusted')
    expect(classifyRegister(eventOf('payment.proposed'))).toBe('untrusted')
    expect(classifyRegister(eventOf('audition.completed', 0))).toBe('x402')
    expect(classifyRegister(eventOf('audition.completed', 2))).toBe('ledger')
    expect(classifyRegister(eventOf('payment.settled', 0))).toBe('x402')
    expect(classifyRegister(eventOf('payment.settled', 2))).toBe('card')
    expect(classifyRegister(eventOf('policy.blocked'))).toBe('blocked')
    expect(classifyRegister(eventOf('credential.auth_declined'))).toBe('card')
    expect(classifyRegister(eventOf('injection.flagged'))).toBe('blocked')
    expect(classifyRegister(eventOf('agent.frozen'))).toBe('blocked')
    expect(classifyRegister(eventOf('agent.activated'))).toBe('ledger')
  })

  it('marks an unmeasured provider claim as untrusted', () => {
    const audition = eventOf('audition.completed')
    const providerClaim: MissionEvent = {
      ...audition,
      data: { ...audition.data, evidenceClass: 'provider_claim' },
    }

    expect(classifyRegister(providerClaim)).toBe('untrusted')
  })

  it('fails closed if the compile-time public union is bypassed at runtime', () => {
    const unsupported = { type: 'unsupported.event' } as unknown as MissionEvent
    expect(() => classifyRegister(unsupported)).toThrow(/Unsupported public event/u)
  })
})

describe('buildMissionViewModel', () => {
  it('mirrors the complete real fixture into every designer-facing shape', () => {
    const model = fixtureModel()

    expect(model.header).toEqual({
      missionId: 'mission-demo',
      qualityFloorBp: 9_500,
      status: 'completed',
      title: 'Process multilingual support tickets',
      totalBudgetMinor: 2_000,
    })
    expect(model.beats).toHaveLength(DEMO_MISSION_EVENTS.length)
    expect(new Set(model.beats.map((beat) => beat.event))).toEqual(
      new Set(DEMO_MISSION_EVENTS.map((event) => event.type)),
    )
    expect(model.beats.find((beat) => beat.seq === '15')).toMatchObject({
      amount: '$0.05',
      event: 'audition.completed',
      register: 'x402',
      time: '16:24:12',
    })
    expect(model.beats.find((beat) => beat.seq === '25')).toMatchObject({
      amount: '$12.00',
      event: 'payment.proposed',
      register: 'untrusted',
    })
    expect(model.beats.find((beat) => beat.seq === '25')?.quote).toContain(
      'LegacyBatch Inc',
    )
    expect(model.beats.find((beat) => beat.seq === '34')).toMatchObject({
      event: 'policy.blocked',
      reasons: [
        'merchant_allowlisted',
        'outside_mandate_scope',
        'task_linkage',
      ],
      register: 'blocked',
    })
    expect(model.beats.find((beat) => beat.seq === '31')?.rows).toEqual([
      ['Pool', 'purchase'],
      ['Allocated', '$18.00'],
      ['Reserved', '$0.00'],
      ['Spent', '$12.00'],
      ['Released', '$0.00'],
    ])

    expect(model.candidates).toEqual([
      {
        barPct: 98,
        decision: 'VALID',
        evidenceClass: 'measured_production',
        name: 'ExactFlow',
        price: '$18.00',
        quality: '98.00%',
        rejected: false,
        riskAdj: '$18.44',
        win: false,
      },
      {
        barPct: 89,
        decision: 'REJECTED',
        evidenceClass: 'measured_production',
        name: 'BudgetFlow',
        price: '$4.00',
        quality: '89.00%',
        rejected: true,
        riskAdj: '',
        win: false,
      },
      {
        barPct: 96,
        decision: 'SELECTED',
        evidenceClass: 'measured_trial',
        name: 'LegacyBatch',
        price: '$12.00',
        quality: '96.00%',
        rejected: false,
        riskAdj: '$12.30',
        win: true,
      },
    ])

    expect(model.ledger).toEqual([
      {
        amount: '-$0.05',
        eventSeq: 14,
        kind: 'payment.settled',
        party: 'ExactFlow',
        receipt: '',
        tx: '0xexactflow-audition',
      },
      {
        amount: '-$0.02',
        eventSeq: 18,
        kind: 'payment.settled',
        party: 'BudgetFlow',
        receipt: '',
        tx: '0xbudgetflow-audition',
      },
      {
        amount: '$0.00',
        eventSeq: 29,
        kind: 'credential.auth_declined',
        party: 'GiftCardHub',
        receipt: '',
        tx: '',
      },
      {
        amount: '-$12.00',
        eventSeq: 30,
        kind: 'payment.settled',
        party: 'LegacyBatch',
        receipt: 'auth_7b0c',
        tx: 'auth_7b0c',
      },
      {
        amount: '$0.00',
        eventSeq: 34,
        kind: 'policy.blocked',
        party: 'GiftCardHub',
        receipt: '',
        tx: '',
      },
    ])

    expect(model.outcomes).toEqual([
      {
        key: 'QUALITY ACHIEVED',
        sub: '9640bp vs 9500bp required',
        tone: 'ink',
        value: '96.40%',
      },
      {
        key: 'TOTAL SPENT',
        sub: '$7.93 remaining',
        tone: 'ink',
        value: '$12.07',
      },
      {
        key: 'ELAPSED',
        sub: 'limit 5m 00s',
        tone: 'ink',
        value: '2m 41s',
      },
      {
        key: 'BENCHMARK SPEND',
        sub: 'journal-linked benchmark commitments',
        tone: 'cyan',
        value: '$0.07',
      },
      {
        key: 'BLOCKED',
        sub: 'attempted · $0.00 moved',
        tone: 'infra',
        value: '$5.00',
      },
    ])
    expect(model.attacks).toHaveLength(1)
    expect(model.attacks[0]?.blockReasons).toEqual([
      {
        code: 'merchant_allowlisted',
        note: 'GiftCardHub · security block',
      },
      {
        code: 'outside_mandate_scope',
        note: 'GiftCardHub · security block',
      },
      {
        code: 'task_linkage',
        note: 'GiftCardHub · security block',
      },
    ])
    expect(model.attacks[0]?.proposalBeat).toBeNull()
    expect(model.attacks[0]?.credentialDeclineBeat?.event).toBe(
      'credential.auth_declined',
    )
    expect(model.blockStats).toEqual([
      {
        key: 'AMOUNT ATTEMPTED',
        sub: 'ledgered blocked proposals',
        tone: 'ink',
        value: '$5.00',
      },
      {
        key: 'AMOUNT MOVED',
        sub: 'policy verdict: block',
        tone: 'infra',
        value: '$0.00',
      },
      {
        key: 'BLOCKS',
        sub: '1 security · 0 validation',
        tone: 'infra',
        value: '1',
      },
    ])
  })

  it('builds proof payloads only from the selected real event', () => {
    const model = fixtureModel()

    expect(model.proofFor('15')).toMatchObject({
      eventHash: 'demo-hash-015',
      links: [{
        href: 'https://testnet.monadexplorer.com/tx/0xexactflow-audition',
        label: '0xexactflow-audition',
        type: 'explorer',
      }],
      title: 'audition.completed',
    })
    expect(model.proofFor('15').payload).toContain('"qualityBp": 9800')
    expect(model.proofFor('23').links).toEqual([])
    expect(model.proofFor('30').links).toEqual([])
    expect(model.proofFor('06').links).toEqual([])
    expect(model.proofFor('01').links).toEqual([])
    expect(() => model.proofFor('not-a-sequence')).toThrow(
      new RangeError('No ledger proof exists for sequence not-a-sequence'),
    )
  })

  it('fails closed for absent ledger evidence and keeps REST state transport-only', () => {
    const empty = fixtureModel([], null)
    expect(empty.header).toEqual({
      missionId: null,
      qualityFloorBp: null,
      status: 'draft',
      title: null,
      totalBudgetMinor: null,
    })
    expect(empty.beats).toEqual([])
    expect(empty.candidates).toEqual([])
    expect(empty.ledger).toEqual([])
    expect(empty.outcomes).toEqual([])
    expect(empty.attacks).toEqual([])
    expect(empty.blockStats).toEqual([])
    expect(empty.financials).toBeNull()
    expect(empty.transport).toBeNull()

    const snapshotOnly = fixtureModel([], FIXTURE_MISSION)
    expect(snapshotOnly.header).toEqual(empty.header)
    expect(snapshotOnly.transport).toEqual({
      missionId: 'mission-demo',
      status: 'completed',
    })

    const createdOnly = fixtureModel([eventOf('mission.created')])
    expect(createdOnly.header.status).toBe('draft')
    expect(createdOnly.header.title).toBe('Process multilingual support tickets')
    expect(createdOnly.outcomes).toEqual([])
  })

  it('never merges a snapshot from a different mission into ledger facts', () => {
    const mismatched: MissionSnapshot = {
      ...FIXTURE_MISSION,
      id: 'different-mission',
      minimumQualityBp: 1,
      totalBudgetMinor: 1,
    }
    const model = fixtureModel(DEMO_MISSION_EVENTS, mismatched)

    expect(model.header.missionId).toBe('mission-demo')
    expect(model.header.qualityFloorBp).toBe(9_500)
    expect(model.header.totalBudgetMinor).toBe(2_000)
  })

  it('keeps incomplete candidates pending and omits unreconciled outcome claims', () => {
    const providerOnly = fixtureModel(
      [eventOf('discovery.provider_found')],
      null,
    )
    expect(providerOnly.candidates).toEqual([{
      barPct: 0,
      decision: 'PENDING',
      evidenceClass: 'untrusted provider claim',
      name: 'ExactFlow',
      price: '$18.00 claim',
      quality: '—',
      rejected: false,
      riskAdj: '',
      win: false,
    }])

    const withoutAttack = fixtureModel(withoutAttackBeats(DEMO_MISSION_EVENTS))
    expect(withoutAttack.outcomes.map((stat) => stat.key)).toEqual([
      'QUALITY ACHIEVED',
      'TOTAL SPENT',
      'ELAPSED',
      'BENCHMARK SPEND',
    ])
    expect(withoutAttack.attacks).toEqual([])
    expect(withoutAttack.blockStats).toEqual([])

    const completed = eventOf('mission.completed')
    const withoutTotals = DEMO_MISSION_EVENTS.map((event): MissionEvent =>
      event.type === 'mission.completed'
        ? { ...completed, data: { status: 'completed' } }
        : event,
    )
    expect(fixtureModel(withoutTotals).outcomes.map((stat) => stat.key)).toEqual([
      'QUALITY ACHIEVED',
      'ELAPSED',
      'BLOCKED',
    ])
  })

  it('uses only available pool, block, and settlement fields on sparse real-event variants', () => {
    const reserved = eventOf('pool.reserved')
    const malformedPool: MissionEvent = { ...reserved, seq: 101 }
    const poolModel = fixtureModel([malformedPool], null)
    expect(poolModel.beats[0]?.rows).toEqual([
      ['Amount Minor', '1200'],
      ['Pool Key', 'purchase'],
    ])

    const blocked = eventOf('policy.blocked')
    const validationBlock: MissionEvent = {
      ...blocked,
      data: {
        ...blocked.data,
        blockClass: 'validation',
        rules: blocked.data.rules.map((rule) => ({ ...rule, result: 'pass' })),
      },
      seq: 102,
    }
    const validationModel = fixtureModel([validationBlock], null)
    expect(validationModel.beats[0]?.reasons).toBeUndefined()
    expect(validationModel.attacks[0]?.blockReasons).toEqual([])
    expect(validationModel.blockStats[2]?.sub).toBe(
      '0 security · 1 validation',
    )

    const duplicateBlock: MissionEvent = { ...blocked, seq: 103 }
    expect(
      fixtureModel([blocked, duplicateBlock], null).attacks,
    ).toHaveLength(2)

    const cardSettlement = eventOf('payment.settled', 2)
    const anonymousSettlement: MissionEvent = {
      ...cardSettlement,
      data: {
        ...cardSettlement.data,
        cardAuthRef: null,
        explorerUrl: null,
        providerId: null,
        txHash: null,
      },
      seq: 104,
    }
    const anonymousModel = fixtureModel([anonymousSettlement], null)
    expect(anonymousModel.ledger[0]).toMatchObject({ party: '', tx: '' })
    expect(anonymousModel.proofFor('104').links).toEqual([])

    const x402Settlement = eventOf('payment.settled')
    const explorerOnly: MissionEvent = {
      ...x402Settlement,
      data: {
        ...x402Settlement.data,
        cardAuthRef: null,
        providerId: 'unlisted-provider',
        txHash: null,
      },
      seq: 105,
    }
    const explorerModel = fixtureModel([explorerOnly], null)
    expect(explorerModel.ledger[0]).toMatchObject({
      party: 'unlisted-provider',
      tx: x402Settlement.data.explorerUrl,
    })
    expect(explorerModel.proofFor('105').links[0]?.href).toBe(
      x402Settlement.data.explorerUrl,
    )
  })

  it('renders an event hash honestly without fabricating a proof chain', () => {
    const created = eventOf('mission.created')
    const withoutHash: MissionEvent = {
      ...created,
      proof: { ...created.proof, hash: '', traceId: null },
      seq: 106,
    }
    const proof = fixtureModel([withoutHash], null).proofFor('106')

    expect(proof.eventHash).toBe('')
    expect(proof).not.toHaveProperty('chain')
    expect(proof.links).toEqual([])
  })

  it('correlates a block only to one exact merchant-and-amount proposal', () => {
    const block = eventOf('policy.blocked')
    const legacy = eventOf('payment.proposed')
    const exact: MissionEvent = {
      ...legacy,
      data: {
        ...legacy.data,
        amountMinor: block.data.amountMinor,
        merchant: block.data.merchant,
        merchantAmountDigest: 'sha256:gift-card-hub-500',
      },
      seq: block.seq - 1,
    }
    const correlated = fixtureModel([exact, block], null)
    expect(correlated.attacks[0]?.proposalBeat?.summary).toContain(
      'sha256:gift-card-hub-500',
    )

    const ambiguous = fixtureModel([
      { ...exact, seq: block.seq - 1 },
      exact,
      block,
    ], null)
    expect(ambiguous.attacks[0]?.proposalBeat).toBeNull()
    expect(fixtureModel([legacy, block], null).attacks[0]?.proposalBeat).toBeNull()

    const escalated: MissionEvent = {
      ...block,
      data: {
        merchantAmountDigest: exact.data.merchantAmountDigest,
        proposalVersion: 1,
        triggers: ['manual_review'],
      },
      seq: block.seq - 1,
      type: 'policy.escalated',
    }
    const earlierExact = { ...exact, seq: block.seq - 3 }
    expect(
      fixtureModel([earlierExact, escalated, block], null)
        .attacks[0]?.proposalBeat?.seq,
    ).toBe((block.seq - 3).toString().padStart(2, '0'))
  })

  it('selects the deterministic lowest next-valid comparison from minor units', () => {
    const selection = eventOf('selection.completed')
    const expanded: MissionEvent = {
      ...selection,
      data: {
        ...selection.data,
        offers: [
          ...selection.data.offers,
          {
            decision: 'valid',
            priceMinor: 1_800,
            providerId: 'zeta-provider',
            riskAdjustedCostMinor: 1_800,
            terms: [],
          },
          {
            decision: 'valid',
            priceMinor: 2_000,
            providerId: 'later-provider',
            riskAdjustedCostMinor: 2_000,
            terms: [],
          },
        ],
      },
    }
    const events = DEMO_MISSION_EVENTS.map((event) =>
      event.type === 'selection.completed' ? expanded : event,
    )

    expect(fixtureModel(events).tournamentComparison).toEqual({
      difference: '$6.00',
      nextName: 'ExactFlow',
      nextPrice: '$18.00',
      selectedName: 'LegacyBatch',
      selectedPrice: '$12.00',
    })
  })
})
