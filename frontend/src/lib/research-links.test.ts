import { describe, expect, it } from 'vitest'
import { backtestHref, researchHref, symbolFromSearch, symbolsFromSearch } from './research-links'

describe('research links', () => {
  it('keeps a symbol as the page that named it wrote it', () => {
    expect(researchHref(' AAPL ')).toBe('/?symbols=AAPL')
    expect(backtestHref('600000')).toBe('/backtest?symbol=600000')
    expect(backtestHref('BRK.B')).toBe('/backtest?symbol=BRK.B')
  })

  it('reads the first code of a list, and states none when absent or blank', () => {
    expect(symbolFromSearch(new URLSearchParams('symbols=aapl,msft'))).toBe('AAPL')
    expect(symbolFromSearch(new URLSearchParams('symbol=600000'))).toBe('600000')
    expect(symbolFromSearch(new URLSearchParams('symbols=aapl、msft'))).toBe('AAPL')
    expect(symbolsFromSearch(new URLSearchParams('symbols=aapl、msft, 600519 '))).toBe('AAPL, MSFT, 600519')
    expect(symbolsFromSearch(new URLSearchParams('symbols=%20'))).toBeNull()
    expect(symbolFromSearch(new URLSearchParams(''))).toBeNull()
    expect(symbolFromSearch(new URLSearchParams('symbols=%20'))).toBeNull()
  })
})
