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
      '它之前有 130 根 bar 的预热,全部为现金。从前一日收盘起读,共 355 个收益:收益 12.00% · 夏普比率 1.20 · 最大回撤 11.00%',
    )
  })
})

describe('sinceFirstTargetLines', () => {
  it('states the date, the warm-up before it and the readings with the benchmark', () => {
    expect(sinceFirstTargetLines(readSinceFirstTarget(RESULT) as never)).toEqual([
      '从首个目标日起 · 2025-07-01',
      '它之前有 130 根 bar 的预热,全部为现金。从前一日收盘起读,共 355 个收益:收益 12.00% · 夏普比率 1.20 · 最大回撤 11.00% · 基准 8.00% · 超额 4.00%',
    ])
  })
})
