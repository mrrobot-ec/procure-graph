import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import type { MissionRow } from '../state/viewModel'
import { HomeView } from './HomeView'

const MISSIONS: readonly MissionRow[] = [
  {
    blocks: '1',
    id: 'mission-demo',
    name: 'Process tickets',
    quality: '96.40%',
    running: false,
    spend: '$12.07 / $20.00',
    status: 'COMPLETED',
  },
  {
    blocks: '0',
    id: 'mission-live',
    name: 'Running mission',
    quality: '',
    running: true,
    spend: '',
    status: 'RUNNING',
  },
]

describe('HomeView', () => {
  it('renders journal-backed mission rows and both actions', async () => {
    const user = userEvent.setup()
    const onNew = vi.fn()
    const onOpen = vi.fn()
    render(<HomeView missions={MISSIONS} onNew={onNew} onOpen={onOpen} />)
    await user.click(screen.getByRole('button', { name: 'New mission' }))
    await user.click(screen.getByRole('button', { name: /Process tickets/u }))
    expect(onNew).toHaveBeenCalledOnce()
    expect(onOpen).toHaveBeenCalledWith(MISSIONS[0])
    expect(screen.getByText('RUNNING')).toHaveClass('running')
  })

  it('fails closed when no mission row is provided', () => {
    render(<HomeView missions={[]} onNew={vi.fn()} onOpen={vi.fn()} />)
    expect(screen.getByText(/No journal-backed mission/u)).toBeInTheDocument()
  })
})
