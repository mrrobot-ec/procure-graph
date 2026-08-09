import { formatBasisPointsAsPercent, formatMinorUnitsAsUsd } from '../lib/format'
import type {
  MissionHeader as MissionHeaderModel,
  ReconciledFinancials,
} from '../state/viewModel'

interface MissionHeaderProps {
  readonly header: MissionHeaderModel
  readonly financials: ReconciledFinancials | null
  readonly replaying: boolean
  readonly onProof: (() => void) | null
  readonly onReplay: (() => void) | null
}

export function MissionHeader({
  financials,
  header,
  onProof,
  onReplay,
  replaying,
}: MissionHeaderProps) {
  const spentMinor = financials?.totalSpentMinor ?? null
  const benchmarkMinor = financials?.benchmarkMinor ?? null
  const purchaseMinor = financials?.purchaseMinor ?? null
  const budgetMinor = header.totalBudgetMinor
  const percent = (value: number | null) =>
    value === null || budgetMinor === null || budgetMinor <= 0
      ? '0%'
      : `${Math.min(100, (value / budgetMinor) * 100).toString()}%`

  return (
    <>
      <header className="mission-header">
        <div className="mission-heading">
          <div className="eyebrow wide">PROCUREGRAPH / MISSION CONTROL</div>
          <h1 className="mission-title">
            {header.title ?? 'Awaiting mission mandate…'}
          </h1>
          <div className="mission-subtitle">
            {header.missionId ?? 'no mission yet'}
            {budgetMinor === null ? null : ` · ${formatMinorUnitsAsUsd(budgetMinor)} mandate`}
            {header.qualityFloorBp === null
              ? null
              : ` · ${formatBasisPointsAsPercent(header.qualityFloorBp)} quality floor`}
          </div>
          <div className="mandate-summary" data-testid="mandate-summary">
            <span className="eyebrow">MANDATE</span>
            {header.qualityFloorBp === null ? null : (
              <span className="mandate-chip">
                floor {header.qualityFloorBp.toString()}bp
              </span>
            )}
            {budgetMinor === null ? null : (
              <span className="mandate-chip">
                budget {formatMinorUnitsAsUsd(budgetMinor)}
              </span>
            )}
            <span className="mono" data-testid="mission-state" style={{ color: '#94A3B8', fontSize: 11 }}>
              {header.status}
            </span>
          </div>
        </div>
        <div className="budget-meter">
          <div className="budget-line">
            <span className="eyebrow">SPENT / BUDGET</span>
            <span className="budget-total">
              {spentMinor === null ? '—' : formatMinorUnitsAsUsd(spentMinor)}{' '}
              <span>/ {budgetMinor === null ? '—' : formatMinorUnitsAsUsd(budgetMinor)}</span>
            </span>
          </div>
          <div className="meter-track" data-testid="budget-meter">
            <span className="meter-segment benchmark" style={{ width: percent(benchmarkMinor) }} />
            <span className="meter-segment purchase" style={{ width: percent(purchaseMinor) }} />
          </div>
          <div className="meter-legend">
            {benchmarkMinor === null ? null : (
              <span><span style={{ color: '#00A3AC' }}>▪</span> benchmark {formatMinorUnitsAsUsd(benchmarkMinor)}</span>
            )}
            {purchaseMinor === null ? null : (
              <span><span style={{ color: '#FF3377' }}>▪</span> purchase {formatMinorUnitsAsUsd(purchaseMinor)}</span>
            )}
            {financials === null ? null : (
              <span>{formatMinorUnitsAsUsd(financials.remainingMinor)} remaining</span>
            )}
          </div>
          <div className="header-actions">
            {onReplay === null ? null : (
              <button className="primary-button" onClick={onReplay} type="button">
                {replaying ? 'Stop replay' : 'Replay run'}
              </button>
            )}
            {onProof === null ? null : (
              <button className="secondary-button" onClick={onProof} type="button">
                Proof
              </button>
            )}
          </div>
        </div>
      </header>
    </>
  )
}
