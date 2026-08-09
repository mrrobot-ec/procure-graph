import { describe, expect, it } from 'vitest'

import { envelope } from '../test/events'
import {
  createTimelineState,
  timelineReducer,
  type MissionEvent,
} from './timeline'

const missionCreated: MissionEvent = {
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

const auditionStarted: MissionEvent = {
  ...envelope(2),
  data: { providerId: 'legacy-batch' },
  type: 'audition.started',
}

describe('timelineReducer', () => {
  it('starts empty without a resume event id', () => {
    expect(createTimelineState()).toEqual({
      events: [],
      failure: null,
      gapCount: 0,
      lastEventId: null,
      missionId: null,
    })
    expect(createTimelineState('mission-demo').missionId).toBe('mission-demo')
  })

  it('orders events by sequence and tracks the latest SSE event id', () => {
    const withSecond = timelineReducer(createTimelineState(), {
      event: auditionStarted,
      lastEventId: 'event-2',
      type: 'event_received',
    })
    const withBoth = timelineReducer(withSecond, {
      event: missionCreated,
      lastEventId: 'event-1',
      type: 'event_received',
    })

    expect(withBoth.events.map((event) => event.seq)).toEqual([1, 2])
    expect(withBoth.gapCount).toBe(0)
    expect(withBoth.lastEventId).toBe('event-1')
    expect(withBoth.missionId).toBe('mission-demo')
  })

  it('deduplicates by sequence while advancing Last-Event-ID', () => {
    const initial = timelineReducer(createTimelineState(), {
      event: missionCreated,
      lastEventId: 'event-1',
      type: 'event_received',
    })
    const replayed = timelineReducer(initial, {
      event: { ...auditionStarted, seq: 1 },
      lastEventId: 'event-1-replay',
      type: 'event_received',
    })

    expect(replayed.events).toEqual([missionCreated])
    expect(replayed.lastEventId).toBe('event-1-replay')
  })

  it('preserves state identity for an exact replay', () => {
    const initial = timelineReducer(createTimelineState(), {
      event: missionCreated,
      lastEventId: 'event-1',
      type: 'event_received',
    })
    const replayed = timelineReducer(initial, {
      event: missionCreated,
      lastEventId: 'event-1',
      type: 'event_received',
    })

    expect(replayed).toBe(initial)
  })

  it('measures sequence gaps and rejects cross-mission contamination', () => {
    const gapped = timelineReducer(createTimelineState('mission-demo'), {
      event: { ...auditionStarted, seq: 4 },
      lastEventId: 'event-4',
      type: 'event_received',
    })
    const withFirst = timelineReducer(gapped, {
      event: missionCreated,
      lastEventId: 'event-1',
      type: 'event_received',
    })
    const rejected = timelineReducer(withFirst, {
      event: { ...auditionStarted, missionId: 'mission-other', seq: 5 },
      lastEventId: 'event-5',
      type: 'event_received',
    })

    expect(withFirst.gapCount).toBe(2)
    expect(rejected.events).toEqual(withFirst.events)
    expect(rejected.failure).toContain('this reducer owns mission-demo')
  })
})
