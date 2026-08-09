import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { required } from '../test/required'
import { FULL_VIEW_MODEL } from '../test/viewModelFixture'
import { AttackView } from './AttackView'

describe('AttackView', () => {
  it('renders one scoped block and the independent credential decline', async () => {
    const user = userEvent.setup()
    const attack = required(FULL_VIEW_MODEL.attacks[0])
    const onOpenProof = vi.fn()
    render(<AttackView attacks={[attack]} onOpenProof={onOpenProof} />)

    expect(screen.getByText(/Nothing moved/u)).toBeInTheDocument()
    expect(screen.getByText('merchant_allowlisted')).toBeInTheDocument()
    expect(screen.queryByText('UNTRUSTED · CORRELATED AGENT PROPOSAL')).not.toBeInTheDocument()
    expect(screen.getByTestId('credential-decline-control')).toHaveTextContent('GiftCardHub')
    await user.click(screen.getByRole('button', { name: 'Open credential decline proof' }))
    expect(onOpenProof).toHaveBeenCalledWith(attack.credentialDeclineBeat)
    await user.click(screen.getByRole('button', { name: /OPEN THE BLOCK/u }))
    expect(onOpenProof).toHaveBeenCalledWith(attack.blockedBeat)
  })

  it('fails closed without a block and renders only an explicitly correlated proposal', () => {
    const { rerender } = render(<AttackView attacks={[]} onOpenProof={vi.fn()} />)
    expect(screen.getByText(/No journal-backed policy block/u)).toBeInTheDocument()

    const attack = required(FULL_VIEW_MODEL.attacks[0])
    const proposal = required(
      FULL_VIEW_MODEL.beats.find((beat) => beat.event === 'payment.proposed'),
    )
    const { quote, ...proposalWithoutQuote } = proposal
    expect(quote).toBeDefined()
    rerender(
      <AttackView
        attacks={[{ ...attack, credentialDeclineBeat: null, proposalBeat: proposalWithoutQuote }]}
        onOpenProof={vi.fn()}
      />,
    )
    expect(screen.getByText(proposal.summary)).toBeInTheDocument()
    expect(screen.queryByTestId('credential-decline-control')).not.toBeInTheDocument()
  })
})
