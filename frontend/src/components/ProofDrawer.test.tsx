import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import type { Proof } from '../state/viewModel'
import { ProofDrawer } from './ProofDrawer'

const FULL_PROOF: Proof = {
  eventHash: 'sha256:event',
  links: [{
    href: 'https://testnet.monadexplorer.com/tx/0xproof',
    label: '0xproof',
    type: 'explorer',
  }],
  payload: '{"event":"mission.created"}',
  title: 'mission.created',
}

describe('ProofDrawer', () => {
  it('renders honest proof links, traps focus, makes background inert, and restores focus', async () => {
    const user = userEvent.setup()
    const onClose = vi.fn()
    const { rerender } = render(
      <>
        <div className="app-background"><button type="button">Return</button></div>
        <ProofDrawer onClose={onClose} proof={null} />
      </>,
    )
    const returnButton = screen.getByRole('button', { name: 'Return' })
    returnButton.focus()
    rerender(
      <>
        <div className="app-background"><button type="button">Return</button></div>
        <ProofDrawer onClose={onClose} proof={FULL_PROOF} />
      </>,
    )

    const background = document.querySelector<HTMLElement>('.app-background')
    expect(background?.inert).toBe(true)
    expect(background).toHaveAttribute('aria-hidden', 'true')
    expect(document.body.style.overflow).toBe('hidden')
    expect(screen.getByRole('dialog')).toHaveTextContent('EVENT HASH')
    expect(screen.queryByText('HASH CHAIN')).not.toBeInTheDocument()
    const explorer = screen.getByRole('link', { name: /0xproof/u })
    expect(explorer).toHaveAttribute('href', FULL_PROOF.links[0]?.href)

    expect(screen.getByRole('button', { name: 'CLOSE' })).toHaveFocus()
    await user.tab({ shift: true })
    expect(explorer).toHaveFocus()
    await user.tab()
    expect(screen.getByRole('button', { name: 'CLOSE' })).toHaveFocus()
    const journal = screen.getByText(FULL_PROOF.payload)
    journal.setAttribute('tabindex', '0')
    journal.focus()
    fireEvent.keyDown(document, { key: 'Tab' })

    fireEvent.keyDown(document, { key: 'Escape' })
    fireEvent.keyDown(document, { key: 'Enter' })
    await user.click(screen.getByRole('button', { name: 'Close proof drawer' }))
    expect(onClose).toHaveBeenCalledTimes(2)

    rerender(
      <>
        <div className="app-background"><button type="button">Return</button></div>
        <ProofDrawer
          onClose={onClose}
          proof={{ ...FULL_PROOF, eventHash: '', links: [] }}
        />
      </>,
    )
    expect(screen.queryByText('EVENT HASH')).not.toBeInTheDocument()
    fireEvent.keyDown(document, { key: 'Tab' })
    rerender(
      <>
        <div className="app-background"><button type="button">Return</button></div>
        <ProofDrawer onClose={onClose} proof={null} />
      </>,
    )
    expect(background?.inert).toBe(false)
    expect(document.body.style.overflow).toBe('')
    expect(screen.getByRole('button', { name: 'Return' })).toHaveFocus()

    background?.setAttribute('aria-hidden', 'false')
    if (background !== null) background.inert = true
    document.body.style.overflow = 'clip'
    rerender(
      <>
        <div className="app-background"><button type="button">Return</button></div>
        <ProofDrawer onClose={onClose} proof={FULL_PROOF} />
      </>,
    )
    const close = screen.getByRole('button', { name: 'CLOSE' })
    close.setAttribute('disabled', '')
    screen.getByRole('link').removeAttribute('href')
    fireEvent.keyDown(document, { key: 'Tab' })
    rerender(
      <>
        <div className="app-background"><button type="button">Return</button></div>
        <ProofDrawer onClose={onClose} proof={null} />
      </>,
    )
    expect(background).toHaveAttribute('aria-hidden', 'false')
    expect(background?.inert).toBe(true)
    expect(document.body.style.overflow).toBe('clip')
    document.body.style.overflow = ''
  })

  it('renders nothing when closed initially', () => {
    const { container } = render(<ProofDrawer onClose={vi.fn()} proof={null} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('handles missing background and active HTML element', () => {
    const activeElement = vi.spyOn(document, 'activeElement', 'get').mockReturnValue(null)
    const { unmount } = render(<ProofDrawer onClose={vi.fn()} proof={FULL_PROOF} />)
    unmount()
    activeElement.mockRestore()
  })
})
