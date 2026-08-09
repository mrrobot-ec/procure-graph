import { afterEach, describe, expect, it, vi } from 'vitest'

import type { MissionEvent } from '../state/timeline'
import { envelope } from '../test/events'
import {
  connectMissionEventStream,
  createSseConnector,
  type EventSourceLike,
  type MissionEventStreamCallbacks,
} from './sse'

const event: MissionEvent = {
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

class FakeEventSource implements EventSourceLike {
  static latest: FakeEventSource | null = null

  readonly close = vi.fn()
  onerror: ((event: Event) => void) | null = null
  onmessage: ((event: MessageEvent<string>) => void) | null = null
  onopen: ((event: Event) => void) | null = null
  readonly url: string

  constructor(url: string) {
    this.url = url
    FakeEventSource.latest = this
  }
}

function createCallbacks(): MissionEventStreamCallbacks {
  return {
    onError: vi.fn(),
    onEvent: vi.fn(),
    onInvalid: vi.fn(),
    onOpen: vi.fn(),
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
  FakeEventSource.latest = null
})

describe('connectMissionEventStream', () => {
  it('delivers typed events, errors, open state, and close through an injected source', () => {
    const source = new FakeEventSource('/unused')
    const callbacks = createCallbacks()
    const connection = connectMissionEventStream(
      '/missions/mission-demo/events',
      'mission-demo',
      callbacks,
      (url) => {
        expect(url).toBe('/missions/mission-demo/events')
        return source
      },
    )

    source.onopen?.(new Event('open'))
    source.onmessage?.(
      new MessageEvent('message', {
        data: JSON.stringify(event),
        lastEventId: 'ledger-1',
      }),
    )
    const transportError = new Event('error')
    source.onerror?.(transportError)
    connection.close()

    expect(callbacks.onOpen).toHaveBeenCalledOnce()
    expect(callbacks.onEvent).toHaveBeenCalledWith(event, 'ledger-1')
    expect(callbacks.onError).toHaveBeenCalledWith(transportError)
    expect(source.close).toHaveBeenCalledOnce()
  })

  it('fails closed for malformed JSON, invalid envelopes, and another mission', () => {
    const source = new FakeEventSource('/unused')
    const callbacks = createCallbacks()
    connectMissionEventStream('/events', 'mission-demo', callbacks, () => source)

    source.onmessage?.(new MessageEvent('message', { data: '{invalid' }))
    source.onmessage?.(new MessageEvent('message', {
      data: JSON.stringify({ ...event, seq: Number.MAX_SAFE_INTEGER + 1 }),
    }))
    source.onmessage?.(new MessageEvent('message', {
      data: JSON.stringify({ ...event, missionId: 'mission-other' }),
    }))

    expect(callbacks.onInvalid).toHaveBeenCalledTimes(3)
    expect(callbacks.onInvalid).toHaveBeenNthCalledWith(1, expect.any(SyntaxError))
    expect(callbacks.onInvalid).toHaveBeenNthCalledWith(2, expect.objectContaining({
      name: 'InvalidMissionEventError',
    }))
    expect(callbacks.onInvalid).toHaveBeenNthCalledWith(3, expect.objectContaining({
      message: 'SSE event mission mission-other does not match mission-demo',
    }))
    expect(callbacks.onEvent).not.toHaveBeenCalled()
    expect(source.close).toHaveBeenCalledTimes(3)
  })

  it('uses the browser EventSource factory by default', () => {
    vi.stubGlobal('EventSource', FakeEventSource)
    const callbacks = createCallbacks()
    const connection = connectMissionEventStream(
      '/browser-events',
      'mission-demo',
      callbacks,
    )

    expect(FakeEventSource.latest?.url).toBe('/browser-events')
    connection.close()
    expect(FakeEventSource.latest?.close).toHaveBeenCalledOnce()
  })
})

describe('createSseConnector', () => {
  it('binds the URL once and connects callbacks on demand', () => {
    const source = new FakeEventSource('/unused')
    const callbacks = createCallbacks()
    const connector = createSseConnector(
      '/missions/mission-demo/events',
      'mission-demo',
      (url) => {
        expect(url).toBe('/missions/mission-demo/events')
        return source
      },
    )

    const connection = connector(callbacks)
    source.onopen?.(new Event('open'))
    connection.close()

    expect(callbacks.onOpen).toHaveBeenCalledOnce()
    expect(source.close).toHaveBeenCalledOnce()
  })

  it('falls back to the browser EventSource factory', () => {
    vi.stubGlobal('EventSource', FakeEventSource)
    const connection = createSseConnector(
      '/browser-sse',
      'mission-demo',
    )(createCallbacks())

    expect(FakeEventSource.latest?.url).toBe('/browser-sse')
    connection.close()
  })
})
