import { describe, expect, it } from 'vitest'

import { readFoldConsistency } from './fold-consistency'

const fold = (testReturn: unknown) => ({ fold: 0, test_return: testReturn })

describe('readFoldConsistency', () => {
  it('reads nothing from a result without folds', () => {
    expect(readFoldConsistency(undefined)).toBeNull()
    expect(readFoldConsistency({})).toBeNull()
    expect(readFoldConsistency({ folds: 'none' })).toBeNull()
    expect(readFoldConsistency({ folds: [] })).toBeNull()
  })

  it('counts only the folds that state a finite return', () => {
    const reading = readFoldConsistency({
      folds: [fold(0.04), fold(-0.01), fold(null), fold(NaN), fold('0.3'), fold(0)],
    })
    expect(reading).not.toBeNull()
    expect(reading?.profitable).toBe(1)
    expect(reading?.total).toBe(3)
    expect(reading?.share).toBeCloseTo(1 / 3, 10)
  })

  it('states the spread of the fold returns in sample standard deviation', () => {
    const reading = readFoldConsistency({ folds: [fold(0.02), fold(0.04), fold(-0.02)] })
    const mean = (0.02 + 0.04 - 0.02) / 3
    const expected = Math.sqrt(((0.02 - mean) ** 2 + (0.04 - mean) ** 2 + (-0.02 - mean) ** 2) / 2)
    expect(reading?.dispersion).toBeCloseTo(expected, 12)
    expect(reading?.median).toBeCloseTo(0.02, 12)
  })

  it('states no spread and no median ordering issue with fewer than two returns', () => {
    expect(readFoldConsistency({ folds: [fold(0.04)] })?.dispersion).toBeNull()
    expect(readFoldConsistency({ folds: [fold(-0.04), fold(0.06), fold(0.01)] })?.median).toBeCloseTo(0.01, 12)
  })
})
