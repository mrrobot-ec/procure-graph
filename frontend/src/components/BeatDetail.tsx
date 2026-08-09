import { COLORS, REGISTER_TOKENS } from '../design/tokens'
import type { Beat } from '../state/viewModel'

interface BeatDetailProps {
  readonly beat: Beat
  readonly onProof: () => void
}

export function BeatDetail({ beat, onProof }: BeatDetailProps) {
  const register = REGISTER_TOKENS[beat.register]
  return (
    <div className="beat-detail" style={{ borderColor: register.frame, boxShadow: register.glow }}>
      <div
        className="detail-register"
        style={{ background: register.headerBackground, color: register.headerForeground }}
      >
        <span>{register.label}</span><span>{beat.time}</span>
      </div>
      <div className="detail-body">
        <div className="detail-event">{beat.event}</div>
        <h3
          className="detail-title"
          style={{ color: beat.register === 'blocked' ? COLORS.infra : COLORS.ink }}
        >
          {beat.headline}
        </h3>
        <div className="slate-copy" style={{ marginTop: 10 }}>{beat.summary}</div>
        {beat.quote === undefined ? null : (
          <div style={{ marginTop: 25 }}>
            <div className="eyebrow">UNTRUSTED PAYLOAD</div>
            <pre className="detail-payload">{beat.quote}</pre>
          </div>
        )}
        {beat.reasons === undefined ? null : (
          <div style={{ marginTop: 25 }}>
            <div className="eyebrow">DETERMINISTIC VERDICT</div>
            <div className="detail-reasons">
              {beat.reasons.map((reason) => (
                <div className="detail-reason" key={reason}>
                  <b>✕</b><span>{reason}</span>
                </div>
              ))}
            </div>
          </div>
        )}
        <dl className="detail-rows">
          {beat.rows.map(([key, value]) => (
            <div className="detail-row" key={key}>
              <dt>{key}</dt><dd>{value}</dd>
            </div>
          ))}
        </dl>
        <button
          className="proof-button"
          onClick={onProof}
          style={{ background: register.button }}
          type="button"
        >
          OPEN PROOF →
        </button>
      </div>
    </div>
  )
}
