import { describe, expect, it } from 'vitest'
import { factorWindowLines, factorWindowTitle, readFactorWindow } from './factor-window'

function sheet(name: string, minBars: number, bars = 240) {
  return { factor_name: name, min_bars: minBars, window_bars: bars }
}

describe('readFactorWindow', () => {
  it('names the factors that need more bars than the window held', () => {
    const reading = readFactorWindow({ tearsheets: { a: sheet('a', 253), b: sheet('b', 6) } })

    expect(reading).toEqual({ windowBars: 240, factors: [{ factor: 'a', minBars: 253, windowBars: 240 }], unlisted: 0 })
    expect(factorWindowTitle(reading!)).toBe('Factor Window Too Short · 240 bars in this window')
    expect(factorWindowLines(reading!)).toEqual([
      'a needs 253 bars and has no value here.',
      'Their rows read no IC and take part in no test. A longer history window gives them a value.',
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
    expect(factorWindowLines(reading)[8]).toBe('2 more factors need more bars.')
  })
})
