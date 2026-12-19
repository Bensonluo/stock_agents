import { describe, expect, it } from 'vitest'
import { readMonteCarlo } from './monte-carlo'

const stated = {
  sims: 1000,
  max_drawdown_median: 0.12,
  max_drawdown_p95: 0.2,
  max_drawdown_worst: 0.31,
  terminal_return_p5: -0.05,
  terminal_return_p95: 0.42,
  run_max_drawdown_share: 0.37,
}

describe('readMonteCarlo', () => {
  it('reads what a run states about its shuffled paths', () => {
    expect(readMonteCarlo(stated)).toEqual({
      sims: 1000,
      maxDrawdownMedian: 0.12,
      maxDrawdownP95: 0.2,
      terminalP5: -0.05,
      terminalP95: 0.42,
      runMaxDrawdownShare: 0.37,
    })
  })

  it('reads null when the run stated no reading', () => {
    expect(readMonteCarlo(null)).toBeNull()
    expect(readMonteCarlo(undefined)).toBeNull()
    expect(readMonteCarlo({})).toBeNull()
    expect(readMonteCarlo('none')).toBeNull()
  })

  it('leaves a reading the run cannot state as null', () => {
    expect(readMonteCarlo({ ...stated, max_drawdown_median: null, terminal_return_p5: 'x' })).toEqual({
      sims: 1000,
      maxDrawdownMedian: null,
      maxDrawdownP95: 0.2,
      terminalP5: null,
      terminalP95: 0.42,
      runMaxDrawdownShare: 0.37,
    })
  })
})
