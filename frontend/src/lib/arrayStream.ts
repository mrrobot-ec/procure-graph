import type { MissionEvent } from '../state/timeline'
import type { MissionEventStreamConnector } from './sse'

export interface ArrayEventStreamOptions {
  /** Delay between ledger events; omit for synchronous component tests. */
  readonly intervalMs?: number
  /** Simulate one transport loss immediately after this sequence. */
  readonly reconnectAfterSeq?: number
  /** Delay before reopening and replaying the last event as SSE does. */
  readonly reconnectDelayMs?: number
}

/**
 * Replays a fixed event array through the standard stream callbacks, so demo
 * data takes the exact same reducer path as live SSE events (one data source,
 * two projections — never hard-coded panel fixtures).
 */
export function createArrayEventStream(
  events: readonly MissionEvent[],
  options: ArrayEventStreamOptions = {},
): MissionEventStreamConnector {
  return (callbacks) => {
    callbacks.onOpen()

    if (options.intervalMs === undefined) {
      for (const event of events) {
        callbacks.onEvent(event, event.seq.toString())
      }

      return { close: () => undefined }
    }

    let nextIndex = 0
    let reconnected = false
    let timer = globalThis.setTimeout(emitNext, options.intervalMs)

    function emitNext() {
      const event = events[nextIndex]

      if (event === undefined) {
        return
      }

      callbacks.onEvent(event, event.seq.toString())
      nextIndex += 1

      if (
        !reconnected &&
        event.seq === options.reconnectAfterSeq &&
        nextIndex < events.length
      ) {
        reconnected = true
        callbacks.onError(new Error(`demo stream disconnected after ${event.seq.toString()}`))
        timer = globalThis.setTimeout(() => {
          callbacks.onOpen()
          // EventSource can redeliver the last acknowledged event. The reducer
          // must deduplicate it before the stream resumes at the next sequence.
          callbacks.onEvent(event, event.seq.toString())
          timer = globalThis.setTimeout(emitNext, options.intervalMs)
        }, options.reconnectDelayMs ?? options.intervalMs)
        return
      }

      timer = globalThis.setTimeout(emitNext, options.intervalMs)
    }

    return {
      close: () => {
        globalThis.clearTimeout(timer)
      },
    }
  }
}
