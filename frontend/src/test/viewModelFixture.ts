import type { MissionSnapshot } from '../lib/api'
import { DEMO_MISSION_EVENTS } from '../state/demoEvents'
import { buildMissionViewModel } from '../state/viewModel'

export const FIXTURE_MISSION: MissionSnapshot = {
  attackSimulationEnabled: true,
  id: 'mission-demo',
  minimumQualityBp: 9_500,
  objective: 'process_support_ticket_batch',
  status: 'completed',
  totalBudgetMinor: 2_000,
}

export const FULL_VIEW_MODEL = buildMissionViewModel({
  events: DEMO_MISSION_EVENTS,
  mission: FIXTURE_MISSION,
})
