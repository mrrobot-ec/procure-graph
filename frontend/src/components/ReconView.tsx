import { COLORS } from '../design/tokens'
import type {
  LedgerLine,
  ReconciliationEvidence,
  Stat,
} from '../state/viewModel'

interface ReconViewProps {
  readonly ledger: readonly LedgerLine[]
  readonly outcomes: readonly Stat[]
  readonly reconciliation: ReconciliationEvidence
  readonly onOpenProof: (line: LedgerLine) => void
}

const TONE_COLORS: Readonly<Record<Stat['tone'], string>> = {
  cyan: COLORS.cyanDark,
  infra: COLORS.infra,
  ink: COLORS.ink,
  pink: COLORS.pink,
}

export function ReconView({
  ledger,
  onOpenProof,
  outcomes,
  reconciliation,
}: ReconViewProps) {
  const total = outcomes.find((outcome) => outcome.key === 'TOTAL SPENT')
  return (
    <div className="page-pad mission-view" data-testid="recon-view">
      <div className="eyebrow">MISSION {reconciliation.status.toUpperCase()}</div>
      <h2 className="section-title" style={{ marginBottom: 25 }}>Verified outcome</h2>
      {outcomes.length === 0 ? (
        <div className="empty-state">Awaiting verified outcome evidence…</div>
      ) : (
        <div className="stats-grid" style={{ marginTop: 0 }}>
          {outcomes.map((outcome) => (
            <div className="stat-card" key={outcome.key}>
              <div className="eyebrow">{outcome.key}</div>
              <div className="stat-value" style={{ color: TONE_COLORS[outcome.tone], marginTop: 15 }}>
                {outcome.value}
              </div>
              <div className="field-note">{outcome.sub}</div>
            </div>
          ))}
        </div>
      )}
      <h3 className="timeline-title" style={{ marginTop: 40 }}>
        {reconciliation.dollarsReconciled
          ? 'Settled dollars reconcile to journal-linked pool commitments'
          : 'Ledger activity'}
      </h3>
      {ledger.length === 0 ? (
        <div className="empty-state" style={{ marginTop: 15 }}>No reconciled ledger lines are available.</div>
      ) : (
        <div className="data-table ledger-table">
          <div className="table-row table-head ledger-grid">
            <div>LINE</div><div>COUNTERPARTY</div><div>AMOUNT</div>
            <div>RECEIPT</div><div>ON-CHAIN / RAIL</div>
          </div>
          {ledger.map((line, index) => (
            <div className="table-row ledger-grid" key={`${line.kind}-${index.toString()}`}>
              <div className="mono" style={{ color: COLORS.mute, fontSize: 12 }}>{line.kind}</div>
              <div>{line.party}</div>
              <div className="mono" style={{ color: line.kind === 'policy.blocked' ? COLORS.infra : COLORS.ink }}>
                {line.amount}
              </div>
              <div className="mono" style={{ color: COLORS.dim, fontSize: 12 }}>{line.receipt || '—'}</div>
              <div>
                <button
                  className="ledger-link"
                  onClick={() => { onOpenProof(line) }}
                  type="button"
                >
                  {line.tx || 'open journal proof'}
                </button>
              </div>
            </div>
          ))}
          <div className="table-row ledger-grid" style={{ fontWeight: 600 }}>
            <div className="mono" style={{ fontSize: 12 }}>TOTAL</div>
            <div style={{ color: COLORS.mute, fontWeight: 400 }}>{ledger.length.toString()} ledger lines</div>
            <div className="mono">{total?.value ?? '—'}</div><div /><div />
          </div>
        </div>
      )}
      <div className="card-row">
        {reconciliation.credentialRecorded ? (
          <div className="info-card">
            <div className="eyebrow">CARD CREDENTIAL</div>
            <div className="timeline-title" style={{ marginTop: 10 }}>Credential event recorded</div>
            <p className="slate-copy">Scope details are shown only from the authoritative credential event.</p>
          </div>
        ) : null}
        {reconciliation.eventHashesAvailable ? (
          <div className="info-card">
            <div className="eyebrow">JOURNAL INTEGRITY</div>
            <div className="timeline-title" style={{ marginTop: 10 }}>Individual event hashes available</div>
            <p className="slate-copy">Chain claims stay hidden until previous-hash or anchor evidence is supplied.</p>
          </div>
        ) : null}
      </div>
    </div>
  )
}
