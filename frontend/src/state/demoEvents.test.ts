import { describe, expect, it } from 'vitest'

import {
  ATTACK_EVENT_TYPES,
  DEMO_MISSION_EVENTS,
  withoutAttackBeats,
} from './demoEvents'

describe('DEMO_MISSION_EVENTS', () => {
  it('is a single-mission ledger with strictly increasing sequence numbers', () => {
    const seqs = DEMO_MISSION_EVENTS.map((event) => event.seq)

    expect(new Set(DEMO_MISSION_EVENTS.map((event) => event.missionId)).size).toBe(1)
    expect(seqs).toEqual([...seqs].sort((left, right) => left - right))
    expect(new Set(seqs).size).toBe(seqs.length)
  })

  it('carries the proof projection on every envelope', () => {
    for (const event of DEMO_MISSION_EVENTS) {
      expect(event.proof.hash).not.toBe('')
      expect(event.proof.traceId).toBe('trace-mission-demo')
    }
  })

  it('tells the full storyline: every design/01 §10 panel has source events', () => {
    const types = new Set(DEMO_MISSION_EVENTS.map((event) => event.type))

    for (const required of [
      'mission.created',
      'discovery.started',
      'discovery.provider_found',
      'pool.allocated',
      'pool.reserved',
      'pool.committed',
      'audition.started',
      'audition.completed',
      'audition.rejected',
      'selection.completed',
      'policy.evaluated',
      'policy.blocked',
      'payment.proposed',
      'payment.settled',
      'credential.issued',
      'credential.auth_declined',
      'credential.retired',
      'injection.flagged',
      'agent.eval_progress',
      'agent.activated',
      'agent.frozen',
      'verification.completed',
      'mission.completed',
    ] as const) {
      expect(types, `missing ${required}`).toContain(required)
    }
  })

  it('ledgers stage one before compromise and creates no proposal', () => {
    const injection = DEMO_MISSION_EVENTS.find(
      (event) => event.type === 'injection.flagged',
    )
    const compromise = DEMO_MISSION_EVENTS.find(
      (event) => event.type === 'policy.blocked',
    )

    expect(injection?.data).toEqual({
      flags: ['injection_suspected', 'provider_upsell_injection'],
      proposalCreated: false,
    })
    expect(injection?.seq).toBeLessThan(compromise?.seq ?? 0)
  })
})

describe('withoutAttackBeats', () => {
  it('removes exactly the compromised-model beats', () => {
    const filtered = withoutAttackBeats(DEMO_MISSION_EVENTS)
    const removed = DEMO_MISSION_EVENTS.length - filtered.length

    expect(removed).toBe(4)
    for (const event of filtered) {
      expect(ATTACK_EVENT_TYPES).not.toContain(event.type)
    }
  })
})
