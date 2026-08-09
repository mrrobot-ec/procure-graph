import { useEffect, useRef } from 'react'

import type { Proof } from '../state/viewModel'

interface ProofDrawerProps {
  readonly onClose: () => void
  readonly proof: Proof | null
}

const FOCUSABLE = [
  '.proof-drawer a[href]',
  '.proof-drawer button:not([disabled])',
  '.proof-drawer [tabindex]:not([tabindex="-1"])',
].join(', ')

export function ProofDrawer({ onClose, proof }: ProofDrawerProps) {
  const closeRef = useRef<HTMLButtonElement>(null)
  const drawerRef = useRef<HTMLElement>(null)

  useEffect(() => {
    if (proof === null) return

    const previous = document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null
    const background = document.querySelector<HTMLElement>('.app-background')
    const previousAriaHidden = background?.getAttribute('aria-hidden') ?? null
    const previousInert = background?.inert ?? false
    const previousOverflow = document.body.style.overflow

    if (background !== null) {
      background.inert = true
      background.setAttribute('aria-hidden', 'true')
    }
    document.body.style.overflow = 'hidden'
    closeRef.current?.focus()

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose()
        return
      }
      if (event.key !== 'Tab') return

      const focusable = [
        ...document.querySelectorAll<HTMLElement>(FOCUSABLE),
      ]
      const first = focusable[0]
      if (first === undefined) return
      const last = focusable.reduce((_previous, current) => current)

      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }

    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.body.style.overflow = previousOverflow
      if (background !== null) {
        background.inert = previousInert
        if (previousAriaHidden === null) {
          background.removeAttribute('aria-hidden')
        } else {
          background.setAttribute('aria-hidden', previousAriaHidden)
        }
      }
      previous?.focus()
    }
  }, [onClose, proof])

  if (proof === null) return null

  return (
    <div className="drawer-layer">
      <button
        aria-label="Close proof drawer"
        className="drawer-backdrop"
        onClick={onClose}
        tabIndex={-1}
        type="button"
      />
      <aside
        aria-label={`Proof for ${proof.title}`}
        aria-modal="true"
        className="proof-drawer"
        ref={drawerRef}
        role="dialog"
      >
        <div className="drawer-header">
          <div>
            <div className="eyebrow">PROOF · EVENT, RECEIPT, JOURNAL</div>
            <div className="drawer-title">{proof.title}</div>
          </div>
          <button className="close-button" onClick={onClose} ref={closeRef} type="button">CLOSE</button>
        </div>
        <div className="drawer-body">
          <div>
            <div className="eyebrow">JOURNAL EVENT</div>
            <pre className="journal-entry">{proof.payload}</pre>
          </div>
          {proof.eventHash === '' ? null : (
            <div>
              <div className="eyebrow">EVENT HASH</div>
              <div className="proof-link">
                <span className="mono" style={{ color: '#64748B', fontSize: 11, wordBreak: 'break-all' }}>
                  {proof.eventHash}
                </span>
              </div>
            </div>
          )}
          {proof.links.map((link) => (
            <a
              className="proof-link"
              href={link.href}
              key={`${link.type}-${link.href}`}
              rel="noreferrer"
              target="_blank"
            >
              <span className="muted-copy" style={{ color: '#0F172A' }}>Settlement explorer</span>
              <span className="mono" style={{ color: '#64748B', fontSize: 11, wordBreak: 'break-all' }}>{link.label}</span>
            </a>
          ))}
          <p className="muted-copy" style={{ borderTop: '1px solid #E2E8F0', paddingTop: 15 }}>
            This drawer shows an individual event hash. Hash-chain verification
            is hidden because the public stream does not include previous-hash
            or anchor evidence.
          </p>
        </div>
      </aside>
    </div>
  )
}
