import { describe, expect, it, vi } from 'vitest'

import { DEMO_MISSION_EVENTS } from '../state/demoEvents'
import type { MissionEvent } from '../state/timeline'
import type { MissionEventStreamCallbacks } from './sse'
import {
  createDemoConnectorFactory,
  demoStreamOptions,
} from './streamSource'

function collectEvents(
  connect: (callbacks: MissionEventStreamCallbacks) => { close(): void },
): readonly MissionEvent[] {
  const received: MissionEvent[] = []
  connect({
    onError: vi.fn(),
    onEvent: (event) => {
      received.push(event)
    },
    onInvalid: vi.fn(),
    onOpen: vi.fn(),
  })
  return received
}

describe('createDemoConnectorFactory', () => {
  it('streams the full storyline when the compromise switch is on', () => {
    const received = collectEvents(createDemoConnectorFactory()(true))
    expect(received).toHaveLength(DEMO_MISSION_EVENTS.length)
  })

  it('streams the storyline without attack beats when the switch is off', () => {
    const received = collectEvents(createDemoConnectorFactory()(false))
    expect(received).toHaveLength(DEMO_MISSION_EVENTS.length - 4)
    expect(received.some((event) => event.type === 'policy.blocked')).toBe(false)
    expect(received.some((event) => event.type === 'credential.auth_declined')).toBe(false)
    expect(received.some((event) => event.type === 'injection.flagged')).toBe(false)
    expect(received.some((event) => event.type === 'agent.frozen')).toBe(false)
  })
})

describe('demoStreamOptions', () => {
  it('keeps normal demo rendering synchronous unless pacing is requested', () => {
    expect(demoStreamOptions('')).toEqual({})
    expect(demoStreamOptions('?demoIntervalMs=invalid')).toEqual({})
    expect(demoStreamOptions('?demoIntervalMs=-1')).toEqual({})
  })

  it('parses the pacing and reconnect seam from non-negative integers', () => {
    expect(
      demoStreamOptions(
        '?demoIntervalMs=40&demoReconnectAfterSeq=12&demoReconnectDelayMs=250',
      ),
    ).toEqual({
      intervalMs: 40,
      reconnectAfterSeq: 12,
      reconnectDelayMs: 250,
    })
    expect(
      demoStreamOptions(
        '?demoIntervalMs=0&demoReconnectAfterSeq=0&demoReconnectDelayMs=',
      ),
    ).toEqual({ intervalMs: 0 })
    expect(
      demoStreamOptions(
        '?demoIntervalMs=1.5&demoReconnectAfterSeq=2&demoReconnectDelayMs=3',
      ),
    ).toEqual({})
  })
})
