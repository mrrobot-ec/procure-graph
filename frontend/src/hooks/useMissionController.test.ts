import { describe, expect, it } from 'vitest'

import { effectiveStreamState } from './useMissionController'

describe('effectiveStreamState', () => {
  it('preserves transport state until reducer integrity fails', () => {
    expect(effectiveStreamState('connected', null)).toBe('connected')
    expect(effectiveStreamState('connected', 'cross-mission event')).toBe('failed')
  })
})
