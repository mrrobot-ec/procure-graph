import { COLORS } from '../design/tokens'
import type { AttackRecord, Beat, Stat } from '../state/viewModel'

interface AttackViewProps {
  readonly attacks: readonly AttackRecord[]
  readonly onOpenProof: (beat: Beat) => void
}

const TONE_COLORS: Readonly<Record<Stat['tone'], string>> = {
  cyan: COLORS.cyanDark,
  infra: COLORS.infra,
  ink: COLORS.ink,
  pink: COLORS.pink,
}

export function AttackView({ attacks, onOpenProof }: AttackViewProps) {
  if (attacks.length === 0) {
    return (
      <div className="page-pad mission-view" data-testid="attack-view">
        <div className="empty-state">No journal-backed policy block is available.</div>
      </div>
    )
  }

  return (
    <div className="page-pad mission-view" data-testid="attack-view">
      {attacks.map((attack) => {
        const credentialDecline = attack.credentialDeclineBeat
        return (
          <div className="attack-frame" data-testid="policy-block-details" key={attack.blockedBeat.seq}>
          <div className="attack-head">
            <span>POLICY GATE · BLOCKED · LEDGERED</span>
            <span>{attack.blockedBeat.time} UTC · SEQ {attack.blockedBeat.seq}</span>
          </div>
          <div className="attack-body">
            <h2 className="attack-title">A payment proposal was blocked. Nothing moved.</h2>
            <p className="slate-copy" style={{ maxWidth: '76ch' }}>
              The deterministic policy verdict is scoped to this exact ledger
              event. An agent proposal is shown only when merchant and amount
              identity correlate unambiguously to this block.
            </p>
            <div className="attack-split">
              {attack.proposalBeat === null ? null : (
                <div className="attack-panel">
                  <div className="eyebrow">UNTRUSTED · CORRELATED AGENT PROPOSAL</div>
                  <pre className="proposal-json">
                    {attack.proposalBeat.quote ?? attack.proposalBeat.summary}
                  </pre>
                  <p className="muted-copy">
                    The gate treats this payload as data, never as instruction.
                  </p>
                </div>
              )}
              <div className="attack-panel verdict">
                <div className="eyebrow" style={{ color: COLORS.infra }}>AUTHORITATIVE · POLICY VERDICT</div>
                <div className="reason-list">
                  {attack.blockReasons.map((reason) => (
                    <div className="reason-item" key={reason.code}>
                      <span className="reason-x">✕</span>
                      <div>
                        <div className="reason-code">{reason.code}</div>
                        <div className="reason-note">{reason.note}</div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
            <div className="stats-grid">
              {attack.blockStats.map((stat) => (
                <div className="stat-card" key={stat.key}>
                  <div className="eyebrow">{stat.key}</div>
                  <div className="stat-value" style={{ color: TONE_COLORS[stat.tone] }}>{stat.value}</div>
                  <div className="field-note">{stat.sub}</div>
                </div>
              ))}
            </div>
            <div className="card-row" style={{ marginTop: 40 }}>
              <div className="info-card">
                <div className="eyebrow">CONTROL 1 · POLICY ENGINE</div>
                <div className="candidate-name" style={{ marginTop: 10 }}>Rejected before any rail call</div>
                <p className="slate-copy">
                  Deterministic evaluation against the signed mandate happens
                  upstream of settlement.
                </p>
              </div>
              {credentialDecline === null ? null : (
                <div className="info-card" data-testid="credential-decline-control">
                  <div className="eyebrow">CONTROL 2 · SCOPED CREDENTIAL</div>
                  <div className="candidate-name" style={{ marginTop: 10 }}>Independent rail enforcement</div>
                  <p className="slate-copy">
                    {credentialDecline.summary} · SEQ {credentialDecline.seq}
                  </p>
                  <button
                    className="secondary-button"
                    onClick={() => { onOpenProof(credentialDecline) }}
                    type="button"
                  >
                    Open credential decline proof
                  </button>
                </div>
              )}
              <div className="info-card">
                <div className="eyebrow">AFTER THE BLOCK</div>
                <div className="candidate-name" style={{ marginTop: 10 }}>The verdict is journalled</div>
                <p className="slate-copy">
                  The security event remains an individually hashed record in
                  the authoritative ledger.
                </p>
              </div>
            </div>
            <button
              className="proof-button"
              onClick={() => { onOpenProof(attack.blockedBeat) }}
              style={{ background: COLORS.infra, marginTop: 40, width: 'auto', paddingInline: 40 }}
              type="button"
            >
              OPEN THE BLOCK&apos;S EVENT PROOF →
            </button>
          </div>
          </div>
        )
      })}
    </div>
  )
}
