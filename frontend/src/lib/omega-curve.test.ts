import { describe, expect, it } from 'vitest'

import { readOmegaCurve, type OmegaCurveMetrics } from './omega-curve'

const metrics: OmegaCurveMetrics = {
  omega_curve: {
    run: [
      [0, 1.08],
      [0.025, 0.9],
    ],
    benchmark: [
      [0, 1.2],
      [0.025, 1.1],
      [0.05, 0.8],
    ],
  },
}

describe('the omega curve', () => {
  it('reads each curve as points at the threshold in percent', () => {
    expect(readOmegaCurve(metrics)).toEqual({
      run: [
        { threshold: 0, omega: 1.08 },
        { threshold: 2.5, omega: 0.9 },
      ],
      benchmark: [
        { threshold: 0, omega: 1.2 },
        { threshold: 2.5, omega: 1.1 },
        { threshold: 5, omega: 0.8 },
      ],
    })
  })

  it('reads no benchmark from a result that states none', () => {
    expect(readOmegaCurve({ omega_curve: { run: [[0, 1.5]], benchmark: null } })).toEqual({
      run: [{ threshold: 0, omega: 1.5 }],
      benchmark: null,
    })
  })

  it('reads nothing from a result that states no curve or one that does not hold', () => {
    expect(readOmegaCurve({})).toBeNull()
    expect(readOmegaCurve({ omega_curve: null })).toBeNull()
    expect(readOmegaCurve({ omega_curve: { run: [], benchmark: null } })).toBeNull()
    expect(readOmegaCurve({ omega_curve: { run: [[0.025, 'x']], benchmark: null } })).toBeNull()
    expect(readOmegaCurve({ omega_curve: { run: [[0.025, 1.2]], benchmark: [[0, 1]] } })).toBeNull()
  })
})
