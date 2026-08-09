import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { FULL_VIEW_MODEL } from '../test/viewModelFixture'
import { required } from '../test/required'
import { LiveView } from './LiveView'

describe('LiveView', () => {
  it('renders all trust registers, selection, proof, and streaming sweep', async () => {
    const user = userEvent.setup()
    const onOpenProof = vi.fn()
    const onSelect = vi.fn()
    const blocked = required(FULL_VIEW_MODEL.beats.find((beat) => beat.register === 'blocked'))
    const first = required(FULL_VIEW_MODEL.beats[0])
    const { rerender } = render(
      <LiveView
        activeSeq={blocked.seq}
        beats={FULL_VIEW_MODEL.beats}
        lastEventId="37"
        onOpenProof={onOpenProof}
        onSelect={onSelect}
        rawEventCount={37}
        streaming
      />,
    )
    expect(screen.getByTestId('stream-sweep')).toBeInTheDocument()
    expect(screen.getAllByText('x402 · M2M').length).toBeGreaterThan(0)
    await user.click(screen.getByTestId(`timeline-event-${first.seq}`))
    expect(onSelect).toHaveBeenCalledWith(first)
    await user.click(screen.getByRole('button', { name: /OPEN PROOF/u }))
    expect(onOpenProof).toHaveBeenCalledWith(blocked)

    rerender(
      <LiveView
        activeSeq="missing"
        beats={FULL_VIEW_MODEL.beats}
        lastEventId={null}
        onOpenProof={onOpenProof}
        onSelect={onSelect}
        rawEventCount={37}
        streaming={false}
      />,
    )
    expect(screen.queryByTestId('stream-sweep')).not.toBeInTheDocument()
  })

  it('fails closed with no journal beats', () => {
    render(
      <LiveView
        activeSeq={null}
        beats={[]}
        lastEventId={null}
        onOpenProof={vi.fn()}
        onSelect={vi.fn()}
        rawEventCount={0}
        streaming={false}
      />,
    )
    expect(screen.getByText(/Awaiting the first journal/u)).toBeInTheDocument()
  })
})
