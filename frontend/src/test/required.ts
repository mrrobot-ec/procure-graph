export function required<T>(value: T | null | undefined, label = 'value'): T {
  if (value === null || value === undefined) {
    throw new Error(`Required test ${label} is missing`)
  }
  return value
}
