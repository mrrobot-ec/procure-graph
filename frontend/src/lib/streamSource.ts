import { DEMO_MISSION_EVENTS, withoutAttackBeats } from '../state/demoEvents'
import type { MissionEvent } from '../state/timeline'
import {
  createArrayEventStream,
  type ArrayEventStreamOptions,
} from './arrayStream'
import type { MissionEventStreamConnector } from './sse'

/** Builds the stream for the current compromise-switch position. */
export type StreamConnectorFactory = (
  compromiseEnabled: boolean,
) => MissionEventStreamConnector

/** Demo source: the seeded storyline, attack beats gated by the switch. */
export function createDemoConnectorFactory(
  events: readonly MissionEvent[] = DEMO_MISSION_EVENTS,
  options: ArrayEventStreamOptions = {},
): StreamConnectorFactory {
  return (compromiseEnabled) =>
    createArrayEventStream(
      compromiseEnabled ? events : withoutAttackBeats(events),
      options,
    )
}

/** Parse the opt-in browser seam used by Playwright to pace/drop the demo feed. */
export function demoStreamOptions(search: string): ArrayEventStreamOptions {
  const params = new URLSearchParams(search)
  const intervalMs = parseNonNegativeInteger(params.get('demoIntervalMs'))

  if (intervalMs === undefined) {
    return {}
  }

  const reconnectAfterSeq = parsePositiveInteger(
    params.get('demoReconnectAfterSeq'),
  )
  const reconnectDelayMs = parseNonNegativeInteger(
    params.get('demoReconnectDelayMs'),
  )

  return {
    intervalMs,
    ...(reconnectAfterSeq === undefined ? {} : { reconnectAfterSeq }),
    ...(reconnectDelayMs === undefined ? {} : { reconnectDelayMs }),
  }
}

function parseNonNegativeInteger(value: string | null): number | undefined {
  if (value === null || value.trim() === '') {
    return undefined
  }

  const parsed = Number(value)
  return Number.isInteger(parsed) && parsed >= 0 ? parsed : undefined
}

function parsePositiveInteger(value: string | null): number | undefined {
  const parsed = parseNonNegativeInteger(value)
  return parsed === undefined || parsed === 0 ? undefined : parsed
}
