import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { FULL_VIEW_MODEL } from '../test/viewModelFixture'
import { required } from '../test/required'
import { TournamentView } from './TournamentView'

describe('TournamentView', () => {
  it('renders authoritative decisions, VM comparison, and benchmark spend', () => {
    render(
      <TournamentView
        benchmarkSpend={FULL_VIEW_MODEL.outcomes.find((stat) => stat.key === 'BENCHMARK SPEND') ?? null}
        candidates={FULL_VIEW_MODEL.candidates}
        comparison={FULL_VIEW_MODEL.tournamentComparison}
        qualityFloorBp={9_500}
      />,
    )
    expect(screen.getByText('SELECTED')).toBeInTheDocument()
    expect(screen.getByText('VALID')).toBeInTheDocument()
    expect(screen.getByText('REJECTED')).toBeInTheDocument()
    expect(screen.getByText('floor rejected')).toBeInTheDocument()
    expect(screen.getByTestId('difference-vs-next-valid-offer')).toHaveTextContent('$6.00')
    expect(screen.getByText('$0.07')).toBeInTheDocument()
  })

  it('fails closed for empty, pending, and incomplete comparisons', () => {
    const { rerender } = render(
      <TournamentView benchmarkSpend={null} candidates={[]} comparison={null} qualityFloorBp={null} />,
    )
    expect(screen.getByText(/No measured candidate evidence/u)).toBeInTheDocument()
    const selected = required(FULL_VIEW_MODEL.candidates.find((candidate) => candidate.win))
    rerender(
      <TournamentView benchmarkSpend={null} candidates={[selected]} comparison={null} qualityFloorBp={null} />,
    )
    expect(screen.getAllByText(/mandate floor/u).length).toBeGreaterThan(1)
    expect(screen.queryByTestId('difference-vs-next-valid-offer')).not.toBeInTheDocument()
    rerender(
      <TournamentView
        benchmarkSpend={null}
        candidates={[{ ...selected, decision: 'PENDING', price: '$18.00 claim', riskAdj: '', win: false }]}
        comparison={null}
        qualityFloorBp={null}
      />,
    )
    expect(screen.getByText('PENDING')).toBeInTheDocument()
  })
})
