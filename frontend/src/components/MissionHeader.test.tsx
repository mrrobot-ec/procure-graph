import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import type { MissionHeader as MissionHeaderModel } from '../state/viewModel'
import { FULL_VIEW_MODEL } from '../test/viewModelFixture'
import { MissionHeader } from './MissionHeader'

const EMPTY_HEADER: MissionHeaderModel = {
  missionId: null,
  qualityFloorBp: null,
  status: 'draft',
  title: null,
  totalBudgetMinor: null,
}

describe('MissionHeader', () => {
  it('renders integer-backed mandate and reconciled spend controls', async () => {
    const user = userEvent.setup()
    const onProof = vi.fn()
    const onReplay = vi.fn()
    const { rerender } = render(
      <MissionHeader
        financials={FULL_VIEW_MODEL.financials}
        header={FULL_VIEW_MODEL.header}
        onProof={onProof}
        onReplay={onReplay}
        replaying={false}
      />,
    )
    expect(screen.getByTestId('mandate-summary')).toHaveTextContent('9500bp')
    expect(screen.getByTestId('budget-meter')).toBeInTheDocument()
    expect(screen.getByText('benchmark $0.07')).toBeInTheDocument()
    expect(screen.getByText('purchase $12.00')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Replay run' }))
    await user.click(screen.getByRole('button', { name: 'Proof' }))
    expect(onReplay).toHaveBeenCalledOnce()
    expect(onProof).toHaveBeenCalledOnce()

    rerender(
      <MissionHeader
        financials={FULL_VIEW_MODEL.financials}
        header={FULL_VIEW_MODEL.header}
        onProof={onProof}
        onReplay={onReplay}
        replaying
      />,
    )
    expect(screen.getByRole('button', { name: 'Stop replay' })).toBeInTheDocument()
  })

  it('hides unreconciled money and handles zero and over-budget meters', () => {
    const { rerender } = render(
      <MissionHeader
        financials={null}
        header={EMPTY_HEADER}
        onProof={null}
        onReplay={null}
        replaying={false}
      />,
    )
    expect(screen.getByText('Awaiting mission mandate…')).toBeInTheDocument()
    expect(screen.queryByRole('button')).not.toBeInTheDocument()

    rerender(
      <MissionHeader
        financials={{ benchmarkMinor: 100, purchaseMinor: 100, remainingMinor: 0, totalSpentMinor: 200 }}
        header={{ ...EMPTY_HEADER, missionId: 'm', title: 'M', totalBudgetMinor: 0 }}
        onProof={null}
        onReplay={null}
        replaying={false}
      />,
    )
    expect(screen.getByText('$2.00')).toBeInTheDocument()
    rerender(
      <MissionHeader
        financials={{ benchmarkMinor: 100, purchaseMinor: 200, remainingMinor: 0, totalSpentMinor: 300 }}
        header={{ ...EMPTY_HEADER, missionId: 'm', title: 'M', totalBudgetMinor: 100 }}
        onProof={null}
        onReplay={null}
        replaying={false}
      />,
    )
    expect(screen.getByText('purchase $2.00')).toBeInTheDocument()
  })
})
