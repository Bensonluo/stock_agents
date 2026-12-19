import { describe, expect, it } from 'vitest'
import { backtestStrategyLabel } from './strategy-label'

describe('backtestStrategyLabel', () => {
  it('reads a strategy the route names in Chinese by that name', () => {
    expect(backtestStrategyLabel({ name: 'sma_crossover', description: 'Simple Moving Average Crossover', description_zh: '简单均线交叉' })).toBe(
      '简单均线交叉'
    )
  })

  it('keeps the English name of a strategy the route names only in English', () => {
    expect(backtestStrategyLabel({ name: 'sma_crossover', description: 'Simple Moving Average Crossover' })).toBe(
      'Simple Moving Average Crossover'
    )
  })
})
