import type { EventProof } from '../state/timeline'

export interface EventEnvelope {
  readonly missionId: string
  readonly occurredAt: string
  readonly proof: EventProof
  readonly schemaVersion: number
  readonly seq: number
}

/** Shared ledger-event envelope for test fixtures; spread it next to type+data. */
export function envelope(seq: number, proof?: Partial<EventProof>): EventEnvelope {
  return {
    missionId: 'mission-demo',
    occurredAt: '2026-08-04T16:24:00.000Z',
    proof: {
      hash: `hash-${seq.toString()}`,
      journalIds: [],
      traceId: 'trace-demo',
      ...proof,
    },
    schemaVersion: 1,
    seq,
  }
}
