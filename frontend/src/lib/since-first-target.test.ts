import { describe, expect, it } from 'vitest'

import { readSinceFirstTarget, sinceFirstTargetLines } from './since-first-target'

const RESULT = {
  since_first_target: {
    date: '2025-07-01',
    bars_before: 130,
    bars: 355,
    total_return: 0.12,
    sharpe: 1.2,
    max_drawdown: 0.11,
    benchmark_total_return: 0.08,
    benchmark_bars: 355,
    excess_vs_benchmark: 0.04,
  },
}

describe('readSinceFirstTarget', () => {
  it('reads the reading a result states', () => {
    expect(readSinceFirstTarget(RESULT)).toEqual(RESULT.since_first_target)
  })

  it('states nothing when the result does not, or the date or the returns do not read', () => {
    expect(readSinceFirstTarget({})).toBeNull()
    expect(readSinceFirstTarget({ since_first_target: null })).toBeNull()
    expect(readSinceFirstTarget({ since_first_target: { date: '2025-07-01' } })).toBeNull()
  })

  it('reads a run without a benchmark', () => {
    const reading = readSinceFirstTarget({
      since_first_target: {
        ...RESULT.since_first_target,
        benchmark_total_return: null,
        benchmark_bars: null,
        excess_vs_benchmark: null,
      },
    })

    expect(reading?.benchmark_total_return).toBeNull()
    expect(reading && sinceFirstTargetLines(reading)[1]).toBe(
      '130 bars of warm-up came before it, all cash. Read from the close before it, over 355 returns: return 12.00% · Sharpe 1.20 · max drawdown 11.00%',
    )
  })
})

describe('sinceFirstTargetLines', () => {
  it('states the date, the warm-up before it and the readings with the benchmark', () => {
    expect(sinceFirstTargetLines(readSinceFirstTarget(RESULT) as never)).toEqual([
      'Since the First Target · from 2025-07-01',
      '130 bars of warm-up came before it, all cash. Read from the close before it, over 355 returns: return 12.00% · Sharpe 1.20 · max drawdown 11.00% · benchmark 8.00% · excess 4.00%',
    ])
  })
})
