import { useEffect, useMemo, useReducer, useState } from 'react'

import type { MissionFormSubmission } from '../components/NewMissionView'
import type { StreamState } from '../components/SideNav'
import {
  ApiRequestError,
  createFetchProcureGraphApi,
  type MissionSnapshot,
} from '../lib/api'
import { createFixtureProcureGraphApi } from '../lib/fixtureApi'
import { formatMinorUnitsAsUsd } from '../lib/format'
import { missionStreamUrl, type AppConfig } from '../lib/runtimeConfig'
import { createSseConnector, type MissionEventStreamConnector } from '../lib/sse'
import { createDemoConnectorFactory, demoStreamOptions } from '../lib/streamSource'
import {
  createTimelineState,
  timelineReducer,
  type EventReceivedAction,
  type TimelineState,
} from '../state/timeline'
import {
  buildMissionViewModel,
  type MissionRow,
} from '../state/viewModel'

type TimelineAction =
  | EventReceivedAction
  | Readonly<{ missionId: string | null; type: 'reset' }>

function timelineWithReset(
  state: TimelineState,
  action: TimelineAction,
): TimelineState {
  return action.type === 'reset'
    ? createTimelineState(action.missionId)
    : timelineReducer(state, action)
}

function commandId(): string {
  return `web-${globalThis.crypto.randomUUID()}`
}

function describeApiFailure(error: unknown): string {
  if (error instanceof ApiRequestError) {
    const label = error.code ?? `HTTP ${error.status.toString()}`
    return `Mission creation failed (${label}): ${error.message}`
  }
  return 'Mission creation failed. The live API is unavailable.'
}

export function effectiveStreamState(
  streamState: StreamState,
  timelineFailure: string | null,
): StreamState {
  return timelineFailure === null ? streamState : 'failed'
}

export function useMissionController(config: AppConfig, search: string) {
  const api = useMemo(
    () => config.mode === 'fixture'
      ? createFixtureProcureGraphApi()
      : createFetchProcureGraphApi(config.apiBaseUrl),
    [config.apiBaseUrl, config.mode],
  )
  const fixtureFactory = useMemo(
    () => createDemoConnectorFactory(undefined, demoStreamOptions(search)),
    [search],
  )
  const [createError, setCreateError] = useState<string | null>(null)
  const [createPending, setCreatePending] = useState(false)
  const [compromiseEnabled, setCompromiseEnabled] = useState(true)
  const [mission, setMission] = useState<MissionSnapshot | null>(null)
  const [replayNonce, setReplayNonce] = useState(0)
  const [streamState, setStreamState] = useState<StreamState>('connecting')
  const [timeline, dispatch] = useReducer(
    timelineWithReset,
    undefined,
    () => createTimelineState(),
  )

  const connector = useMemo<MissionEventStreamConnector | null>(() => {
    if (config.mode === 'fixture') {
      void replayNonce
      return fixtureFactory(compromiseEnabled)
    }
    return mission === null
      ? null
      : createSseConnector(
          missionStreamUrl(config.sseBaseUrl, mission.id),
          mission.id,
        )
  }, [compromiseEnabled, config.mode, config.sseBaseUrl, fixtureFactory, mission, replayNonce])

  useEffect(() => {
    if (connector === null) return
    const connection = connector({
      onError: () => { setStreamState('error') },
      onEvent: (event, lastEventId) => {
        dispatch({ event, lastEventId, type: 'event_received' })
        if (config.mode === 'fixture' && event.type === 'mission.completed') {
          setStreamState('connected')
        }
      },
      onInvalid: () => { setStreamState('failed') },
      onOpen: () => {
        setStreamState(config.mode === 'fixture' ? 'streaming' : 'connected')
      },
    })
    return () => { connection.close() }
  }, [config.mode, connector])

  const model = useMemo(
    () => buildMissionViewModel({ events: timeline.events, mission }),
    [mission, timeline.events],
  )

  const missionRows = useMemo<readonly MissionRow[]>(() => {
    const { header } = model
    if (
      header.missionId === null ||
      header.title === null ||
      header.totalBudgetMinor === null
    ) return []

    const quality = model.outcomes.find((stat) => stat.key === 'QUALITY ACHIEVED')
    const spent = model.outcomes.find((stat) => stat.key === 'TOTAL SPENT')
    const blocks = model.blockStats.find((stat) => stat.key === 'BLOCKS')
    const budget = formatMinorUnitsAsUsd(header.totalBudgetMinor)
    return [{
      blocks: blocks?.value ?? '',
      id: header.missionId,
      name: header.title,
      quality: quality?.value ?? '',
      running: header.status === 'running',
      spend: spent === undefined ? '' : `${spent.value} / ${budget}`,
      status: header.status.toUpperCase(),
    }]
  }, [model])

  const replay = () => {
    dispatch({ missionId: null, type: 'reset' })
    setStreamState('streaming')
    setReplayNonce((value) => value + 1)
  }

  const createMission = async ({ compromised, request }: MissionFormSubmission) => {
    setCreatePending(true)
    setCreateError(null)
    try {
      const created = await api.createMission(request, commandId())
      await api.setCompromisedSimulation(created.id, compromised)
      await api.runMission(created.id)
      const current = await api.getMission(created.id)
      setMission(current)
      setCompromiseEnabled(compromised)
      setStreamState(config.mode === 'fixture' ? 'streaming' : 'connecting')
      dispatch({ missionId: created.id, type: 'reset' })
      setReplayNonce((value) => value + 1)
      return true
    } catch (error: unknown) {
      setCreateError(describeApiFailure(error))
      return false
    } finally {
      setCreatePending(false)
    }
  }

  return {
    createError,
    createMission,
    createPending,
    missionRows,
    model,
    replay,
    streamState: effectiveStreamState(streamState, timeline.failure),
    timeline,
  }
}
