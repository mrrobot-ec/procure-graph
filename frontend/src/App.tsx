import { useCallback, useState } from 'react'

import './App.css'
import { AttackView } from './components/AttackView'
import { HomeView } from './components/HomeView'
import { LiveView } from './components/LiveView'
import { MissionHeader } from './components/MissionHeader'
import { NewMissionView } from './components/NewMissionView'
import { ProofDrawer } from './components/ProofDrawer'
import { ReconView } from './components/ReconView'
import { SideNav, type AppView } from './components/SideNav'
import { TournamentView } from './components/TournamentView'
import { proofForLedgerLine } from './design/ledgerProof'
import { useMissionController } from './hooks/useMissionController'
import { resolveAppConfig } from './lib/runtimeConfig'
import type { Beat, LedgerLine, Proof } from './state/viewModel'

const MISSION_VIEWS: readonly Readonly<{ label: string; view: AppView }>[] = [
  { label: 'Live Execution', view: 'live' },
  { label: 'Provider Tournament', view: 'tournament' },
  { label: 'Security Block', view: 'attack' },
  { label: 'Reconciliation', view: 'recon' },
]

function App() {
  const config = resolveAppConfig(
    window.location.search,
    import.meta.env,
    window.__PROCUREGRAPH_CONFIG__,
  )
  const controller = useMissionController(config, window.location.search)
  const { model, timeline } = controller
  const [activeView, setActiveView] = useState<AppView>('live')
  const [proof, setProof] = useState<Proof | null>(null)
  const [selectedSeq, setSelectedSeq] = useState<string | null>(null)
  const currentBeat = model.beats.at(-1)
  const activeSeq = model.beats.some((beat) => beat.seq === selectedSeq)
    ? selectedSeq
    : (currentBeat?.seq ?? null)

  const openProof = useCallback((beat: Beat) => {
    setProof(model.proofFor(beat.seq))
  }, [model])
  const closeProof = useCallback(() => { setProof(null) }, [])
  const openLedgerProof = (line: LedgerLine) => {
    setProof(proofForLedgerLine(model, line))
  }
  const replay = () => {
    controller.replay()
    setProof(null)
    setSelectedSeq(null)
    setActiveView('live')
  }
  const mandateBeat = model.beats.find((beat) => beat.event === 'mission.created') ?? null
  const inMission = !['home', 'new'].includes(activeView)

  return (
    <div className="app-shell">
      <div className="app-background">
        <SideNav
          activeView={activeView}
          eventCount={timeline.events.length}
          gapCount={timeline.gapCount}
          missionId={model.header.missionId}
          onNavigate={setActiveView}
          streamState={controller.streamState}
        />
        <main className="main-shell">
          {inMission ? (
            <>
              <MissionHeader
                financials={model.financials}
                header={model.header}
                onProof={mandateBeat === null ? null : () => { openProof(mandateBeat) }}
                onReplay={config.mode === 'fixture' ? replay : null}
                replaying={controller.streamState === 'streaming'}
              />
              <nav aria-label="Mission sections" className="mission-tabs">
                {MISSION_VIEWS.map((item) => (
                  <button
                    className={`mission-tab${activeView === item.view ? ' active' : ''}`}
                    key={item.view}
                    onClick={() => { setActiveView(item.view) }}
                    type="button"
                  >
                    {item.label}
                  </button>
                ))}
              </nav>
            </>
          ) : null}
          {activeView === 'home' ? (
            <HomeView
              missions={controller.missionRows}
              onNew={() => { setActiveView('new') }}
              onOpen={() => { setActiveView('live') }}
            />
          ) : null}
          {activeView === 'new' ? (
            <NewMissionView
              error={controller.createError}
              onCancel={() => { setActiveView('home') }}
              onCreate={(submission) => {
                void controller.createMission(submission).then((created) => {
                  if (created) setActiveView('live')
                })
              }}
              pending={controller.createPending}
            />
          ) : null}
          {activeView === 'live' ? (
            <LiveView
              activeSeq={activeSeq}
              beats={model.beats}
              lastEventId={timeline.lastEventId}
              onOpenProof={openProof}
              onSelect={(beat) => { setSelectedSeq(beat.seq) }}
              rawEventCount={timeline.events.length}
              streaming={controller.streamState === 'streaming'}
            />
          ) : null}
          {activeView === 'tournament' ? (
            <TournamentView
              benchmarkSpend={model.outcomes.find((stat) => stat.key === 'BENCHMARK SPEND') ?? null}
              candidates={model.candidates}
              comparison={model.tournamentComparison}
              qualityFloorBp={model.header.qualityFloorBp}
            />
          ) : null}
          {activeView === 'attack' ? (
            <AttackView attacks={model.attacks} onOpenProof={openProof} />
          ) : null}
          {activeView === 'recon' ? (
            <ReconView
              ledger={model.ledger}
              onOpenProof={openLedgerProof}
              outcomes={model.outcomes}
              reconciliation={model.reconciliation}
            />
          ) : null}
        </main>
      </div>
      <ProofDrawer onClose={closeProof} proof={proof} />
    </div>
  )
}

export default App
