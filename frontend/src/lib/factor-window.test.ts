import { describe, expect, it } from 'vitest'
import { factorWindowLines, factorWindowTitle, readFactorWindow } from './factor-window'

function sheet(name: string, minBars: number, bars = 240) {
  return { factor_name: name, min_bars: minBars, window_bars: bars }
}

describe('readFactorWindow', () => {
  it('names the factors that need more bars than the window held', () => {
    const reading = readFactorWindow({ tearsheets: { a: sheet('a', 253), b: sheet('b', 6) } })

    expect(reading).toEqual({ windowBars: 240, factors: [{ factor: 'a', minBars: 253, windowBars: 240 }], unlisted: 0 })
    expect(factorWindowTitle(reading!)).toBe('因子历史窗口不足 · 本窗口 240 根 bar')
    expect(factorWindowLines(reading!)).toEqual([
      'a 需要 253 根 bar,这里没有取值。',
      '它们的行读不到 IC,也不参与检验。拉长历史窗口后才有取值。',
    ])
  })

  it('returns null when every factor fits, the need equals the window, or nothing is stated', () => {
    expect(readFactorWindow({ tearsheets: { a: sheet('a', 240), b: sheet('b', 20) } })).toBeNull()
    expect(readFactorWindow({ tearsheets: { a: { factor_name: 'a' } } })).toBeNull()
    expect(readFactorWindow({})).toBeNull()
  })

  it('lists at most eight factors and counts the rest', () => {
    const sheets = Object.fromEntries(Array.from({ length: 10 }, (_, i) => [`f${i}`, sheet(`f${i}`, 253)]))
    const reading = readFactorWindow({ tearsheets: sheets })!

    expect(reading.factors).toHaveLength(8)
    expect(reading.unlisted).toBe(2)
    expect(factorWindowLines(reading)[8]).toBe('另有 2 个因子需要的 bar 数更多。')
  })
})
