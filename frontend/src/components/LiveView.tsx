import { REGISTER_TOKENS } from '../design/tokens'
import type { Beat } from '../state/viewModel'
import { BeatDetail } from './BeatDetail'

interface LiveViewProps {
  readonly activeSeq: string | null
  readonly beats: readonly Beat[]
  readonly lastEventId: string | null
  readonly rawEventCount: number
  readonly streaming: boolean
  readonly onOpenProof: (beat: Beat) => void
  readonly onSelect: (beat: Beat) => void
}

export function LiveView({
  activeSeq,
  beats,
  lastEventId,
  onOpenProof,
  onSelect,
  rawEventCount,
  streaming,
}: LiveViewProps) {
  const active = beats.find((beat) => beat.seq === activeSeq) ?? beats.at(-1)
  return (
    <div
      className="live-layout"
      data-last-event-id={lastEventId ?? ''}
      data-raw-event-count={rawEventCount}
      data-testid="mission-stream"
    >
      <section className="timeline" data-testid="timeline-panel">
        <div className="timeline-heading">
          <h2 className="timeline-title">Ledger evidence</h2>
          <span className="mono" data-testid="timeline-count" style={{ color: '#64748B', fontSize: 11 }}>
            {beats.length.toString()} journalled beats · {rawEventCount.toString()} raw events
          </span>
        </div>
        {beats.length === 0 ? (
          <div className="empty-state">Awaiting the first journal-backed event…</div>
        ) : (
          <div className="timeline-list">
            {beats.map((beat) => {
              const register = REGISTER_TOKENS[beat.register]
              const selected = beat.seq === active?.seq
              return (
                <button
                  className="beat-wrap"
                  data-testid={`timeline-event-${beat.seq}`}
                  key={beat.seq}
                  onClick={() => { onSelect(beat) }}
                  type="button"
                >
                  <span
                    className="beat-dot"
                    style={{
                      background: register.dot,
                      border: `1px solid ${register.dotBorder}`,
                      borderRadius: register.dotRadius,
                    }}
                  />
                  <span
                    className={`beat-card${selected ? ' active' : ''}${selected && beat.register === 'blocked' ? ' blocked' : ''}`}
                    style={{
                      background: register.cardBackground,
                      borderColor: register.cardBorder,
                      borderStyle: register.cardBorderStyle,
                      display: 'block',
                    }}
                  >
                    <span className="beat-meta">
                      <span className="beat-seq">{beat.seq}</span>
                      <span className="beat-event" style={{ color: register.event }}>{beat.event}</span>
                      <span
                        className="register-tag"
                        style={{
                          background: register.tagBackground,
                          borderColor: register.tagBorder,
                          color: register.tagForeground,
                        }}
                      >
                        {beat.register === 'x402' ? 'x402 · M2M' : beat.register.toUpperCase()}
                      </span>
                      <span className="beat-time">{beat.time}</span>
                    </span>
                    <span className="beat-body">
                      <span className="beat-title" style={{ color: register.title }}>{beat.title}</span>
                      <span className="beat-amount" style={{ color: register.amount }}>{beat.amount}</span>
                    </span>
                  </span>
                </button>
              )
            })}
            {streaming ? (
              <div className="stream-sweep" data-testid="stream-sweep">
                <span className="stream-sweep-dot" />
                <div className="stream-sweep-line"><span /></div>
              </div>
            ) : null}
          </div>
        )}
      </section>
      {active === undefined ? null : (
        <aside className="beat-detail-column">
          <BeatDetail beat={active} onProof={() => { onOpenProof(active) }} />
        </aside>
      )}
    </div>
  )
}
