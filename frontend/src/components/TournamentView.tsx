import { COLORS } from '../design/tokens'
import type { Candidate, Stat, TournamentComparison } from '../state/viewModel'

interface TournamentViewProps {
  readonly candidates: readonly Candidate[]
  readonly benchmarkSpend: Stat | null
  readonly comparison: TournamentComparison | null
  readonly qualityFloorBp: number | null
}

export function TournamentView({
  benchmarkSpend,
  candidates,
  comparison,
  qualityFloorBp,
}: TournamentViewProps) {
  const selected = candidates.find((candidate) => candidate.win)

  return (
    <div className="page-pad mission-view" data-testid="tournament-view">
      <div className="page-title-row">
        <div>
          <div className="eyebrow">BLIND AUDITION</div>
          <h2 className="section-title">Provider tournament</h2>
        </div>
        <span className="draft-tag">SCORING POLICY · JOURNALLED</span>
      </div>
      <p className="muted-copy" style={{ maxWidth: '72ch' }}>
        Providers are paid a machine-to-machine benchmark fee to be measured on
        a held-out sample. Price alone does not win: candidates below the mandate
        floor are rejected before risk-adjusted price is compared.
      </p>
      {candidates.length === 0 ? (
        <div className="empty-state" style={{ marginTop: 40 }}>
          No measured candidate evidence is available yet.
        </div>
      ) : (
        <div className="data-table" data-testid="tournament-table">
          <div className="table-row table-head tournament-grid">
            <div>PROVIDER</div><div>QUALITY</div><div>EVIDENCE</div>
            <div>PRICE</div><div>RISK-ADJUSTED</div><div>DECISION</div>
          </div>
          {candidates.map((candidate) => {
            const qualityColor = candidate.rejected
              ? COLORS.infra
              : candidate.win
                ? COLORS.pink
                : COLORS.ink
            return (
              <div
                className={`table-row tournament-grid candidate-row${candidate.win ? ' selected' : ''}`}
                data-testid={`tournament-row-${candidate.name.toLowerCase().replaceAll(/[^a-z0-9]+/gu, '-')}`}
                key={candidate.name}
              >
                <div>
                  <div className="candidate-name">{candidate.name}</div>
                  <div className="quality-track">
                    <span style={{ background: qualityColor, width: `${candidate.barPct.toString()}%` }} />
                  </div>
                </div>
                <div className="mono" style={{ color: qualityColor, fontSize: 18, fontWeight: 600 }}>
                  {candidate.quality}
                </div>
                <div className="mono" style={{ color: COLORS.slate, fontSize: 14 }}>
                  {candidate.evidenceClass}
                </div>
                <div className="mono" style={{ fontSize: 14 }}>{candidate.price}</div>
                <div className="mono" style={{ color: candidate.rejected ? COLORS.infra : COLORS.ink, fontSize: 14 }}>
                  {candidate.riskAdj === '' && candidate.rejected ? 'floor rejected' : candidate.riskAdj}
                </div>
                <div>
                  <span className={`decision-tag ${candidate.decision.toLowerCase()}`}>
                    {candidate.decision}
                  </span>
                </div>
              </div>
            )
          })}
        </div>
      )}
      <div className="card-row">
        {selected === undefined ? null : (
          <div className="info-card">
            <div className="eyebrow">SELECTION FUNCTION</div>
            <div className="mono" style={{ marginTop: 15, fontSize: 13, lineHeight: '24px' }}>
              filter(quality ≥ {qualityFloorBp === null ? 'mandate floor' : `${qualityFloorBp.toString()}bp`})<br />
              argmin(risk_adjusted_price)<br />
              → {selected.name} · {selected.quality} · {selected.riskAdj}
            </div>
            <p className="muted-copy">
              No model output participates in this step. The proposal the agent
              writes is an input to the gate, not a decision.
            </p>
          </div>
        )}
        {comparison === null ? null : (
          <div className="info-card" data-testid="difference-vs-next-valid-offer">
            <div className="eyebrow">DIFFERENCE VS NEXT VALID OFFER</div>
            <div className="big-number">{comparison.difference}</div>
            <p className="slate-copy">
              {comparison.nextName} was scored at {comparison.nextPrice}.{' '}
              {comparison.selectedName} clears the floor for {comparison.selectedPrice}.
            </p>
          </div>
        )}
        {benchmarkSpend === null ? null : (
          <div className="info-card cyan">
            <div className="eyebrow" style={{ color: COLORS.cyanDark }}>x402 · MACHINE-TO-MACHINE</div>
            <div className="big-number" style={{ color: COLORS.cyanDark }}>{benchmarkSpend.value}</div>
            <p className="slate-copy">{benchmarkSpend.sub}</p>
          </div>
        )}
      </div>
    </div>
  )
}
