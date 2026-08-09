import { afterEach, describe, expect, it, vi } from 'vitest'

import type { MissionEvent } from '../state/timeline'
import { envelope } from '../test/events'
import { createArrayEventStream } from './arrayStream'

const events: readonly MissionEvent[] = [
  { ...envelope(1), data: { status: 'running' }, type: 'mission.started' },
  {
    ...envelope(2),
    data: { providerId: 'legacy-batch' },
    type: 'audition.started',
  },
]

describe('createArrayEventStream', () => {
  it('opens, replays every event with its seq as Last-Event-ID, and closes', () => {
    const onEvent = vi.fn()
    const onOpen = vi.fn()
    const connection = createArrayEventStream(events)({
      onError: vi.fn(),
      onEvent,
      onInvalid: vi.fn(),
      onOpen,
    })

    expect(onOpen).toHaveBeenCalledOnce()
    expect(onEvent).toHaveBeenNthCalledWith(1, events[0], '1')
    expect(onEvent).toHaveBeenNthCalledWith(2, events[1], '2')
    expect(() => {
      connection.close()
    }).not.toThrow()
  })

  it('paces events, simulates reconnect, and redelivers one duplicate', () => {
    vi.useFakeTimers()
    const onError = vi.fn()
    const onEvent = vi.fn()
    const onOpen = vi.fn()
    const connection = createArrayEventStream(events, {
      intervalMs: 10,
      reconnectAfterSeq: 1,
      reconnectDelayMs: 20,
    })({ onError, onEvent, onInvalid: vi.fn(), onOpen })

    expect(onEvent).not.toHaveBeenCalled()
    vi.advanceTimersByTime(10)
    expect(onEvent).toHaveBeenLastCalledWith(events[0], '1')
    expect(onError).toHaveBeenCalledOnce()

    vi.advanceTimersByTime(20)
    expect(onOpen).toHaveBeenCalledTimes(2)
    expect(onEvent).toHaveBeenLastCalledWith(events[0], '1')

    vi.runAllTimers()
    expect(onEvent).toHaveBeenLastCalledWith(events[1], '2')
    connection.close()
  })

  it('does not reconnect after the final event and can cancel a pending timer', () => {
    vi.useFakeTimers()
    const onError = vi.fn()
    const onEvent = vi.fn()
    const connection = createArrayEventStream(events.slice(0, 1), {
      intervalMs: 10,
      reconnectAfterSeq: 1,
    })({ onError, onEvent, onInvalid: vi.fn(), onOpen: vi.fn() })

    vi.advanceTimersByTime(10)
    expect(onEvent).toHaveBeenCalledOnce()
    expect(onError).not.toHaveBeenCalled()
    connection.close()
    vi.runAllTimers()
    expect(onEvent).toHaveBeenCalledOnce()
  })

  it('uses the event interval as the default reconnect delay', () => {
    vi.useFakeTimers()
    const onOpen = vi.fn()
    const connection = createArrayEventStream(events, {
      intervalMs: 10,
      reconnectAfterSeq: 1,
    })({ onError: vi.fn(), onEvent: vi.fn(), onInvalid: vi.fn(), onOpen })

    vi.runAllTimers()
    expect(onOpen).toHaveBeenCalledTimes(2)
    connection.close()
  })
})

afterEach(() => {
  vi.useRealTimers()
})
