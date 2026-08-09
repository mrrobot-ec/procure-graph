import { describe, expect, it } from 'vitest'

import { DEMO_MISSION_EVENTS } from '../state/demoEvents'
import { createFixtureProcureGraphApi } from './fixtureApi'

describe('createFixtureProcureGraphApi', () => {
  it('provides deterministic mission, ledger, agent, and proof behavior only when selected', async () => {
    const api = createFixtureProcureGraphApi()
    const mission = await api.createMission({ nl_request: 'ignored fixture input' }, 'cmd')
    await expect(api.getMission(mission.id)).resolves.toEqual(mission)
    await expect(api.runMission(mission.id)).resolves.toEqual(mission)
    await expect(api.setCompromisedSimulation(mission.id, false)).resolves.toBeUndefined()
    await expect(api.approveMission(mission.id, { approver: 'a', decided_at: '2026-08-04T00:00:00Z', merchant_amount_digest: 'd', proposal_id: 'p', proposal_version: 1 })).resolves.toBeUndefined()
    await expect(api.rejectMission(mission.id, { approver: 'a', decided_at: '2026-08-04T00:00:00Z', merchant_amount_digest: 'd', proposal_id: 'p', proposal_version: 1 })).resolves.toBeUndefined()

    await expect(api.getLedgerEvents(mission.id)).resolves.toHaveLength(DEMO_MISSION_EVENTS.length)
    await expect(api.getLedgerEvents(mission.id, 36)).resolves.toHaveLength(1)
    await expect(api.getLedgerSummary(mission.id)).resolves.toMatchObject({ chain_valid: true })

    const agent = await api.createAgent({ description: 'd', name: 'n', rules: [] })
    const prompt = await api.generatePrompt(agent.agent_id, 'd')
    await expect(api.getEvaluationProgress(agent.agent_id)).resolves.toMatchObject({ status: 'passed' })
    await expect(api.getEvalReport(prompt.prompt_version_id)).resolves.toMatchObject({ determinism_passes: 5 })
    await expect(api.activateAgent(agent.agent_id, { prompt_version_id: prompt.prompt_version_id })).resolves.toMatchObject({ activated: true })
  })
})
