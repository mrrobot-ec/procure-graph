export type AppView =
  | 'attack'
  | 'home'
  | 'live'
  | 'new'
  | 'recon'
  | 'tournament'

export type StreamState = 'connecting' | 'connected' | 'error' | 'failed' | 'streaming'

interface SideNavProps {
  readonly activeView: AppView
  readonly eventCount: number
  readonly gapCount: number
  readonly missionId: string | null
  readonly onNavigate: (view: AppView) => void
  readonly streamState: StreamState
}

const PRIMARY: readonly Readonly<{ label: string; view: AppView }>[] = [
  { label: 'Missions', view: 'home' },
  { label: 'New mission', view: 'new' },
]

const MISSION: readonly Readonly<{ label: string; view: AppView }>[] = [
  { label: 'Live Execution', view: 'live' },
  { label: 'Provider Tournament', view: 'tournament' },
  { label: 'Security Block', view: 'attack' },
  { label: 'Reconciliation', view: 'recon' },
]

export function SideNav({
  activeView,
  eventCount,
  gapCount,
  missionId,
  onNavigate,
  streamState,
}: SideNavProps) {
  const label =
    streamState === 'streaming'
      ? 'SSE STREAMING'
      : streamState === 'error'
        ? 'SSE INTERRUPTED'
        : streamState === 'failed'
          ? 'SSE DATA REJECTED'
        : streamState === 'connecting'
          ? 'SSE CONNECTING'
          : 'SSE CONNECTED'
  const sub =
    streamState === 'streaming'
      ? `replaying fixture · ${eventCount.toString()} received`
      : gapCount === 0
        ? `${eventCount.toString()} events`
        : `${eventCount.toString()} events · ${gapCount.toString()} sequence gaps`

  return (
    <aside className="side-nav">
      <button className="brand" onClick={() => { onNavigate('home') }} type="button">
        <span className="brand-mark" />
        <span className="brand-name">ProcureGraph</span>
      </button>
      <div className="nav-scroll">
        {PRIMARY.map((item) => (
          <button
            className={`nav-button${activeView === item.view ? ' active' : ''}`}
            key={item.view}
            onClick={() => { onNavigate(item.view) }}
            type="button"
          >
            {item.label}
          </button>
        ))}
        <div className="nav-label">{missionId ?? 'NO LEDGER MISSION'}</div>
        <nav aria-label="Mission views">
          {MISSION.map((item) => (
            <button
              className={`nav-button${activeView === item.view ? ' active' : ''}`}
              key={item.view}
              onClick={() => { onNavigate(item.view) }}
              type="button"
            >
              <span>{item.label}</span>
              {item.view === 'live' ? <span className="nav-live-dot" /> : null}
              {item.view === 'attack' ? <span className="nav-block-dot" /> : null}
            </button>
          ))}
        </nav>
      </div>
      <div className="nav-status">
        <div className="nav-status-line" data-testid="stream-status">
          <span className={`nav-status-dot${streamState === 'error' || streamState === 'failed' ? ' error' : ''}`} />
          <span>{label}</span>
        </div>
        <div className="nav-status-sub">{sub}</div>
      </div>
    </aside>
  )
}
