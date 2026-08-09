import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { NewMissionView, type MissionFormSubmission } from './NewMissionView'
import { required } from '../test/required'

describe('NewMissionView', () => {
  it('mirrors validation, live JSON, switches, and submission', async () => {
    const user = userEvent.setup()
    const onCancel = vi.fn()
    const onCreate = vi.fn<(submission: MissionFormSubmission) => void>()
    const { rerender } = render(
      <NewMissionView error={null} onCancel={onCancel} onCreate={onCreate} pending={false} />,
    )

    expect(screen.getByTestId('mandate-json')).toHaveTextContent('"nl_request"')
    for (const category of ['ai_services', 'data_processing', 'software']) {
      await user.click(screen.getByRole('button', { name: new RegExp(category, 'u') }))
    }
    expect(screen.getByText('Select at least one allowed category.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /gift_cards/u }))

    const purchase = screen.getByRole('textbox', { name: 'purchase pool' })
    const benchmark = screen.getByRole('textbox', { name: 'benchmark pool' })
    const contingency = screen.getByRole('textbox', { name: 'contingency pool' })
    await user.clear(purchase)
    expect(screen.getByText(/Purchase pool must be greater/u)).toBeInTheDocument()
    await user.clear(benchmark)
    await user.clear(contingency)
    expect(screen.getByLabelText('Budget pool allocation').firstElementChild).toHaveStyle({ width: '0%' })
    await user.type(purchase, '18')

    const floor = screen.getByRole('textbox', { name: 'Quality floor' })
    await user.clear(floor)
    expect(screen.getByText('⚠ must be between 0 and 100')).toBeInTheDocument()
    await user.type(floor, '101')
    expect(screen.getByText('⚠ must be between 0 and 100')).toBeInTheDocument()
    await user.clear(floor)
    await user.type(floor, '95')
    expect(screen.getByText('9500bp enforced by the gate')).toBeInTheDocument()

    for (const [name, replacement] of [
      ['Mission slug', 'new_slug'],
      ['Display title', 'New title'],
      ['What must be achieved', 'A measured objective'],
    ] as const) {
      const field = screen.getByRole(name === 'What must be achieved' ? 'textbox' : 'textbox', { name })
      await user.clear(field)
      await user.type(field, replacement)
    }
    const expiry = screen.getByRole('textbox', { name: 'Authorization expiry' })
    const limit = screen.getByRole('textbox', { name: 'Time limit' })
    await user.clear(expiry)
    await user.type(expiry, '30')
    await user.clear(limit)
    await user.type(limit, '7')

    await user.click(screen.getByRole('switch', { name: /recurring_purchases/u }))
    await user.click(screen.getByRole('switch', { name: /simulate_compromised_model/u }))
    await user.click(screen.getByRole('button', { name: 'Discard' }))
    const preview = JSON.parse(
      screen.getByTestId('mandate-json').textContent,
    ) as MissionFormSubmission['request']
    await user.click(screen.getByRole('button', { name: 'Sign mandate and run mission' }))
    expect(onCancel).toHaveBeenCalledOnce()
    const submission = required(onCreate.mock.calls[0]?.[0])
    expect(submission.compromised).toBe(false)
    expect(submission.request).toEqual(preview)
    expect(submission.request.nl_request).toContain('Mission slug: new_slug.')
    expect(submission.request.nl_request).toContain('Display title: New title.')
    expect(submission.request.nl_request).toContain('Quality floor: exactly 9500 basis points.')
    expect(submission.request.nl_request).toContain('Time limit: 7 minutes.')
    expect(submission.request.nl_request).toContain('Allowed categories: gift_cards.')

    rerender(
      <NewMissionView error="Mission creation failed (bad_mandate)" onCancel={onCancel} onCreate={onCreate} pending />,
    )
    expect(screen.getByRole('alert')).toHaveTextContent('bad_mandate')
    expect(screen.getByRole('button', { name: 'Signing mandate…' })).toBeDisabled()
  })
})
