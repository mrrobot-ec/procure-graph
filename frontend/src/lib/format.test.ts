import { describe, expect, it } from 'vitest'

import {
  formatBasisPointsAsPercent,
  formatMinorUnitsAsUsd,
} from './format'

describe('money formatting', () => {
  it('formats integer minor units as USD', () => {
    expect(formatMinorUnitsAsUsd(1_207)).toBe('$12.07')
    expect(formatMinorUnitsAsUsd(-125)).toBe('-$1.25')
  })

  it('rejects fractional and unsafe minor units', () => {
    expect(() => formatMinorUnitsAsUsd(1.5)).toThrow('safe integer')
    expect(() => formatMinorUnitsAsUsd(Number.MAX_VALUE)).toThrow('safe integer')
  })
})

describe('quality formatting', () => {
  it('formats integer basis points with two decimal places', () => {
    expect(formatBasisPointsAsPercent(9_640)).toBe('96.40%')
    expect(formatBasisPointsAsPercent(0)).toBe('0.00%')
    expect(formatBasisPointsAsPercent(10_000)).toBe('100.00%')
  })

  it('rejects fractional and out-of-range basis points', () => {
    expect(() => formatBasisPointsAsPercent(9_500.5)).toThrow('safe integer')
    expect(() => formatBasisPointsAsPercent(-1)).toThrow('negative')
    expect(() => formatBasisPointsAsPercent(10_001)).toThrow('exceed')
  })
})
