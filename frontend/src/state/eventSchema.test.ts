import { describe, expect, it } from 'vitest'

import { DEMO_MISSION_EVENTS } from './demoEvents'
import { InvalidMissionEventError, parseMissionEvent } from './eventSchema'

describe('parseMissionEvent', () => {
  it('accepts every shipped public event shape for exactly one mission', () => {
    for (const event of DEMO_MISSION_EVENTS) {
      expect(parseMissionEvent(event, 'mission-demo')).toEqual(event)
    }
  })

  it('rejects structurally invalid and cross-mission envelopes fail closed', () => {
    const event = DEMO_MISSION_EVENTS[0]
    expect(event).toBeDefined()
    expect(() => parseMissionEvent({ ...event, proof: {} }, 'mission-demo')).toThrow(
      new InvalidMissionEventError('SSE event failed the public ledger schema'),
    )
    expect(() => parseMissionEvent(event, 'mission-other')).toThrow(
      new InvalidMissionEventError(
        'SSE event mission mission-demo does not match mission-other',
      ),
    )
  })
})
