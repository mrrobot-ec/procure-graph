import type { MissionEvent } from '../state/timeline'
import { parseMissionEvent } from '../state/eventSchema'

export interface MissionEventStreamCallbacks {
  readonly onError: (error: unknown) => void
  readonly onInvalid: (error: unknown) => void
  readonly onEvent: (event: MissionEvent, lastEventId: string) => void
  readonly onOpen: () => void
}

export interface EventSourceLike {
  close(): void
  onerror: ((event: Event) => void) | null
  onmessage: ((event: MessageEvent<string>) => void) | null
  onopen: ((event: Event) => void) | null
}

export type EventSourceFactory = (url: string) => EventSourceLike

export interface MissionEventConnection {
  close(): void
}

/** A ready-to-open stream: the page connects callbacks, the source is fixed. */
export type MissionEventStreamConnector = (
  callbacks: MissionEventStreamCallbacks,
) => MissionEventConnection

const browserEventSourceFactory: EventSourceFactory = (url) => new EventSource(url)

export function connectMissionEventStream(
  url: string,
  expectedMissionId: string,
  callbacks: MissionEventStreamCallbacks,
  createEventSource: EventSourceFactory = browserEventSourceFactory,
): MissionEventConnection {
  const eventSource = createEventSource(url)

  eventSource.onopen = callbacks.onOpen
  eventSource.onerror = (event) => {
    callbacks.onError(event)
  }
  eventSource.onmessage = (message) => {
    try {
      const event = parseMissionEvent(JSON.parse(message.data) as unknown, expectedMissionId)
      callbacks.onEvent(event, message.lastEventId)
    } catch (error: unknown) {
      eventSource.close()
      callbacks.onInvalid(error)
    }
  }

  return {
    close: () => {
      eventSource.close()
    },
  }
}

export function createSseConnector(
  url: string,
  expectedMissionId: string,
  createEventSource: EventSourceFactory = browserEventSourceFactory,
): MissionEventStreamConnector {
  return (callbacks) => connectMissionEventStream(
    url,
    expectedMissionId,
    callbacks,
    createEventSource,
  )
}
