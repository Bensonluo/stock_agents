import { describe, expect, it } from 'vitest'
import { backtestErrorZh } from './api-error'

describe('backtestErrorZh', () => {
  it('names the symbol a data refusal could not price', () => {
    expect(backtestErrorZh('No data available for AAPL in 2021-01-01..2024-01-01')).toMatch(
      /^没有取到 AAPL 这段日期的行情/,
    )
    expect(backtestErrorZh('No data found for 600000')).toMatch(/^没有取到 600000 这段日期的行情/)
  })

  it('reads the window and horizon rules in the page words', () => {
    expect(backtestErrorZh('train_bars and test_bars must be positive')).toBe(
      '训练窗口和测试窗口的根数要填正数。',
    )
  })

  it('keeps a refusal it does not know as the backend stated it', () => {
    expect(backtestErrorZh('Unknown strategy foo')).toBe('Unknown strategy foo')
  })
})
