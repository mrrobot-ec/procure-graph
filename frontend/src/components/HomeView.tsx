import type { MissionRow } from '../state/viewModel'

interface HomeViewProps {
  readonly missions: readonly MissionRow[]
  readonly onNew: () => void
  readonly onOpen: (mission: MissionRow) => void
}

export function HomeView({ missions, onNew, onOpen }: HomeViewProps) {
  return (
    <div className="page-pad" data-testid="home-view">
      <div className="eyebrow wide">PROCUREGRAPH / MISSIONS</div>
      <div className="page-title-row">
        <div style={{ flex: '1 1 420px', minWidth: 0 }}>
          <h1 className="page-title">Missions</h1>
          <p className="muted-copy" style={{ maxWidth: '64ch' }}>
            An autonomous agent proposes. Deterministic policy decides. The rail
            settles. Every mission below is a complete evidence chain you can open
            and check.
          </p>
        </div>
        <button className="primary-button" onClick={onNew} type="button">
          New mission
        </button>
      </div>
      <div className="data-table">
        <div className="table-row table-head mission-grid">
          <div>MISSION</div><div>QUALITY</div><div>SPENT / BUDGET</div>
          <div>BLOCKS</div><div>STATUS</div>
        </div>
        {missions.map((mission) => (
          <button
            className="table-row mission-grid mission-row"
            key={mission.id}
            onClick={() => { onOpen(mission) }}
            type="button"
          >
            <span>
              <span className="mission-name">{mission.name}</span>
              <span className="mission-id" style={{ display: 'block' }}>{mission.id}</span>
            </span>
            <span className="mono" style={{ color: mission.quality === '' ? '#94A3B8' : '#0F172A', fontSize: 14 }}>
              {mission.quality}
            </span>
            <span className="mono" style={{ fontSize: 14 }}>{mission.spend}</span>
            <span className="mono" style={{ color: mission.blocks === '0' ? '#64748B' : '#FF4422', fontSize: 14 }}>
              {mission.blocks}
            </span>
            <span>
              <span className={`status-tag${mission.running ? ' running' : ''}`}>
                {mission.status}
              </span>
            </span>
          </button>
        ))}
        {missions.length === 0 ? (
          <div className="empty-state">No journal-backed mission is available yet.</div>
        ) : null}
      </div>
    </div>
  )
}
