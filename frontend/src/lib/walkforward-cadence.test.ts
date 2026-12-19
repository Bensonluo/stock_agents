import { describe, expect, it } from 'vitest'
import { readWalkForwardCadence, walkForwardCadenceLine } from './walkforward-cadence'

describe('readWalkForwardCadence', () => {
  it('reads the cadence a result states', () => {
    expect(readWalkForwardCadence({ rebalance_freq: 'biweekly' })).toBe('biweekly')
  })

  it('reads nothing from a result that states none or one outside the four', () => {
    expect(readWalkForwardCadence({ folds: [] })).toBeNull()
    expect(readWalkForwardCadence({ rebalance_freq: 'hourly' })).toBeNull()
    expect(readWalkForwardCadence({ rebalance_freq: null })).toBeNull()
    expect(readWalkForwardCadence(undefined)).toBeNull()
  })

  it('names the cadence and that every fold ran at it', () => {
    expect(walkForwardCadenceLine('weekly')).toBe('Rebalance Cadence · Weekly, in every fold')
  })
})
