import { describe, expect, it } from 'vitest'
import { readDistribution } from './distribution'

describe('readDistribution', () => {
  it('reads what a run states about the shape of its bar returns', () => {
    expect(readDistribution({ cvar_95_daily: -0.012, tail_ratio: 1.4, var_95_daily: -0.006 })).toEqual({
      cvar95: -0.012,
      var95: -0.006,
      tailRatio: 1.4,
    })
  })

  it('reads null when the result stated no reading', () => {
    expect(readDistribution(null)).toBeNull()
    expect(readDistribution(undefined)).toBeNull()
    expect(readDistribution({})).toBeNull()
    expect(readDistribution('x')).toBeNull()
  })

  it('keeps a reading the run cannot state as null', () => {
    expect(readDistribution({ cvar_95_daily: null, tail_ratio: null })).toEqual({
      cvar95: null,
      var95: null,
      tailRatio: null,
    })
  })
})
