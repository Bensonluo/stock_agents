import { describe, expect, it } from 'vitest'
import { monteCarloCards } from './monteCarloCards'

describe('monteCarloCards', () => {
  it('states nothing when the run stated no reading', () => {
    expect(monteCarloCards(null)).toEqual([])
    expect(monteCarloCards({})).toEqual([])
  })

  it('states the three drawdown readings, a reading it lacks as a dash', () => {
    expect(
      monteCarloCards(
        { sims: 1000, max_drawdown_median: 0.09, max_drawdown_p95: 0.14, run_max_drawdown_share: 0.4 },
        'OOS ',
      ),
    ).toEqual([
      { label: 'OOS Shuffled Max Drawdown', value: '9.00%' },
      { label: 'OOS Shuffled Max Drawdown (95th)', value: '14.00%' },
      { label: "OOS Shuffled Paths Drawing This Run's", value: '40.00%' },
    ])
    expect(monteCarloCards({ sims: 500 })[0].value).toBe('—')
  })
})
