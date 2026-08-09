import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { FULL_VIEW_MODEL } from '../test/viewModelFixture'
import { required } from '../test/required'
import { ReconView } from './ReconView'

describe('ReconView', () => {
  it('renders outcome and ledger proof controls', async () => {
    const user = userEvent.setup()
    const onOpenProof = vi.fn()
    render(
      <ReconView ledger={FULL_VIEW_MODEL.ledger} onOpenProof={onOpenProof} outcomes={FULL_VIEW_MODEL.outcomes} reconciliation={FULL_VIEW_MODEL.reconciliation} />,
    )
    expect(screen.getByText('96.40%')).toBeInTheDocument()
    expect(screen.getAllByText('open journal proof').length).toBeGreaterThan(0)
    const buttons = screen.getAllByRole('button')
    await user.click(required(buttons[0]))
    expect(onOpenProof).toHaveBeenCalledWith(FULL_VIEW_MODEL.ledger[0])
  })

  it('fails closed while outcome and ledger evidence are absent', () => {
    render(
      <ReconView
        ledger={[]}
        onOpenProof={vi.fn()}
        outcomes={[]}
        reconciliation={{
          credentialRecorded: false,
          dollarsReconciled: false,
          eventHashesAvailable: false,
          status: 'failed',
        }}
      />,
    )
    expect(screen.getByText(/Awaiting verified outcome/u)).toBeInTheDocument()
    expect(screen.getByText(/No reconciled ledger lines/u)).toBeInTheDocument()
    expect(screen.getByText('MISSION FAILED')).toBeInTheDocument()
    expect(screen.queryByText('Credential event recorded')).not.toBeInTheDocument()
    expect(screen.queryByText('Individual event hashes available')).not.toBeInTheDocument()
  })
})
