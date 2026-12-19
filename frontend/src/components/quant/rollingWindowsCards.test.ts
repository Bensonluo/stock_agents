import { describe, expect, it } from 'vitest'

import { benchmarkWindowCards, rollingWindowsCards } from './rollingWindowsCards'

const reading = {
  rolling_windows_63: 200,
  rolling_positive_share_63: 0.61,
  rolling_windows_252: null,
  rolling_positive_share_252: null,
  rolling_extremes: {
    '63': { best: 0.1205, best_end: '2024-06-28', worst: -0.0801, worst_end: '2024-08-30' },
    '252': null,
  },
}

describe('rollingWindowsCards', () => {
  it('states the windows and their extremes as the /quant result does', () => {
    expect(rollingWindowsCards(reading)).toEqual([
      { label: 'Positive 3M Windows', value: '61.0% of 200' },
      { label: 'Best 3M Window', value: '+12.05% (2024-06-28)' },
      { label: 'Worst 3M Window', value: '-8.01% (2024-08-30)' },
    ])
  })

  it('drops a window the curve is too short to hold', () => {
    // No year of windows: that pair of cards is left out, not dashed.
    expect(rollingWindowsCards(reading).map((card) => card.label)).not.toContain('Positive 1Y Windows')
  })

  it('prefixes each label for an out-of-sample curve', () => {
    expect(rollingWindowsCards(reading, 'OOS ')[0]?.label).toBe('OOS Positive 3M Windows')
  })

  it('states nothing for a curve that states none', () => {
    expect(rollingWindowsCards(null)).toEqual([])
    expect(rollingWindowsCards(undefined)).toEqual([])
  })
})

describe('benchmarkWindowCards', () => {
  it('states how many of the benchmark windows made money', () => {
    expect(benchmarkWindowCards(reading)).toEqual([
      { label: 'Benchmark Positive 3M Windows', value: '61.0% of 200' },
    ])
  })

  it('reads the benchmark cards with the prefix the section carries', () => {
    expect(benchmarkWindowCards(reading, 'OOS ')[0]?.label).toBe(
      'OOS Benchmark Positive 3M Windows',
    )
  })

  it('states nothing for a run without a benchmark reading', () => {
    expect(benchmarkWindowCards(null)).toEqual([])
    expect(benchmarkWindowCards(undefined)).toEqual([])
  })
})
