const USD_FORMATTER = new Intl.NumberFormat('en-US', {
  currency: 'USD',
  currencyDisplay: 'symbol',
  maximumFractionDigits: 2,
  minimumFractionDigits: 2,
  style: 'currency',
})

function requireSafeInteger(value: number, label: string): void {
  if (!Number.isSafeInteger(value)) {
    throw new RangeError(`${label} must be a safe integer`)
  }
}

export function formatMinorUnitsAsUsd(minorUnits: number): string {
  requireSafeInteger(minorUnits, 'minorUnits')
  return USD_FORMATTER.format(minorUnits / 100)
}

export function formatBasisPointsAsPercent(basisPoints: number): string {
  requireSafeInteger(basisPoints, 'basisPoints')

  if (basisPoints < 0) {
    throw new RangeError('basisPoints cannot be negative')
  }

  if (basisPoints > 10_000) {
    throw new RangeError('basisPoints cannot exceed 10000')
  }

  return `${(basisPoints / 100).toFixed(2)}%`
}
