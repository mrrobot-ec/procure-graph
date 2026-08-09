import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { SideNav, type AppView, type StreamState } from './SideNav'

describe('SideNav', () => {
  it('mirrors every connection state and routes every navigation control', async () => {
    const user = userEvent.setup()
    const onNavigate = vi.fn<(view: AppView) => void>()
    const { rerender } = render(
      <SideNav activeView="home" eventCount={0} gapCount={0} missionId={null} onNavigate={onNavigate} streamState="connecting" />,
    )

    expect(screen.getByTestId('stream-status')).toHaveTextContent('SSE CONNECTING')
    for (const name of [
      'ProcureGraph',
      'Missions',
      'New mission',
      'Live Execution',
      'Provider Tournament',
      'Security Block',
      'Reconciliation',
    ]) {
      await user.click(screen.getByRole('button', { name }))
    }
    expect(onNavigate.mock.calls.map(([view]) => view)).toEqual([
      'home', 'home', 'new', 'live', 'tournament', 'attack', 'recon',
    ])

    for (const [streamState, label] of [
      ['streaming', 'SSE STREAMING'],
      ['error', 'SSE INTERRUPTED'],
      ['failed', 'SSE DATA REJECTED'],
      ['connected', 'SSE CONNECTED'],
    ] as const satisfies readonly (readonly [StreamState, string])[]) {
      rerender(
        <SideNav activeView="attack" eventCount={12} gapCount={2} missionId="mission-real" onNavigate={onNavigate} streamState={streamState} />,
      )
      expect(screen.getByTestId('stream-status')).toHaveTextContent(label)
    }
    expect(screen.getByText('mission-real')).toBeInTheDocument()
    expect(screen.getByText('12 events · 2 sequence gaps')).toBeInTheDocument()
  })
})
