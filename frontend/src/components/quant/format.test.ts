import { describe, expect, it } from 'vitest'
import { fmtMoney, fmtNum, fmtPct, parseSymbols } from './format'

describe('quant panel formatters', () => {
  it('renders finite numbers at the requested precision', () => {
    expect(fmtNum(1.61666, 2)).toBe('1.62')
    expect(fmtNum(0.062, 4)).toBe('0.0620')
    expect(fmtPct(0.142, 2)).toBe('14.20%')
    expect(fmtPct(0.89, 1)).toBe('89.0%')
    expect(fmtPct(-0.064, 2)).toBe('-6.40%')
  })

  it('falls back to an em dash for missing or non-finite values', () => {
    for (const missing of [null, undefined, Number.NaN, Number.POSITIVE_INFINITY]) {
      expect(fmtNum(missing)).toBe('—')
      expect(fmtPct(missing)).toBe('—')
      expect(fmtMoney(missing)).toBe('—')
    }
  })

  it('groups money with a fixed two-decimal scale regardless of the runtime locale', () => {
    expect(fmtMoney(1000000)).toBe('1,000,000.00')
    expect(fmtMoney(255000.5)).toBe('255,000.50')
    expect(fmtMoney(-1234.567)).toBe('-1,234.57')
  })

  it('splits a free-text ticker list into uppercased symbols in input order', () => {
    expect(parseSymbols('')).toEqual([])
    expect(parseSymbols('  ')).toEqual([])
    expect(parseSymbols('aapl, msft  nvda\tjpm')).toEqual(['AAPL', 'MSFT', 'NVDA', 'JPM'])
    expect(parseSymbols('600519, 0700.HK')).toEqual(['600519', '0700.HK'])
  })

  it('keeps duplicates so an over-long list is reported rather than silently trimmed', () => {
    const duplicated = Array.from({ length: 51 }, () => 'AAPL').join(',')
    expect(parseSymbols(duplicated)).toHaveLength(51)
  })
})
