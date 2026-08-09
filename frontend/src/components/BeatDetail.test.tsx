import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { FULL_VIEW_MODEL } from '../test/viewModelFixture'
import { required } from '../test/required'
import { BeatDetail } from './BeatDetail'

describe('BeatDetail', () => {
  it('renders ledger, untrusted, and blocked optional evidence', async () => {
    const user = userEvent.setup()
    const onProof = vi.fn()
    const untrusted = required(FULL_VIEW_MODEL.beats.find((beat) => beat.register === 'untrusted'))
    const blocked = required(FULL_VIEW_MODEL.beats.find((beat) => beat.event === 'policy.blocked'))
    const ledger = required(FULL_VIEW_MODEL.beats.find((beat) => beat.register === 'ledger'))

    const { rerender } = render(<BeatDetail beat={untrusted} onProof={onProof} />)
    expect(screen.getByText('UNTRUSTED PAYLOAD')).toBeInTheDocument()
    rerender(<BeatDetail beat={blocked} onProof={onProof} />)
    expect(screen.getByText('DETERMINISTIC VERDICT')).toBeInTheDocument()
    rerender(<BeatDetail beat={ledger} onProof={onProof} />)
    await user.click(screen.getByRole('button', { name: /OPEN PROOF/u }))
    expect(onProof).toHaveBeenCalledOnce()
  })
})
