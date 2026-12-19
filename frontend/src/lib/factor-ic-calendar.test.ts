import { describe, expect, it } from 'vitest'
import { buildIcCalendar, cellShade } from './factor-ic-calendar'

function cell(month: string, ic: number | null) {
  return { month, runs: ic === null ? 0 : 20, ic_mean: ic }
}
function year(year: number, ic: number | null) {
  return { year, runs: ic === null ? 0 : 240, ic_mean: ic, ic_positive_rate: ic === null ? null : 0.6, t_stat: ic === null ? null : 2.1, t_stat_nw: ic === null ? null : 1.4 }
}
function sheet(name: string) {
  return {
    factor_name: name,
    horizons: {
      '1': { ic_calendar: { yearly: [year(2024, 0.03)], monthly: [cell('2024-01', 0.02), cell('2024-02', null), cell('2024-03', -0.04)] } },
      '5': { ic_calendar: { yearly: [year(2024, -0.01)], monthly: [cell('2024-01', 0.05), cell('2024-03', 0)] } },
    },
  }
}

describe('buildIcCalendar', () => {
  it('lays one column per factor, a shared row per period and a dash where a factor states none', () => {
    const reading = buildIcCalendar({ tearsheets: { a: sheet('a'), b: sheet('b') } }, '5')!
    expect(reading.factors).toEqual(['a', 'b'])
    expect(reading.months).toEqual([
      { period: '2024-01', cells: [0.05, 0.05] },
      { period: '2024-03', cells: [0, 0] },
    ])
    expect(reading.years).toEqual([{ period: '2024', cells: [{ icMean: -0.01, tStatNw: 1.4 }, { icMean: -0.01, tStatNw: 1.4 }] }])
  })

  it('reads the horizon it is asked for and falls back to the shortest stated one', () => {
    expect(buildIcCalendar({ tearsheets: { a: sheet('a') } }, '1')!.months[1]).toEqual({ period: '2024-02', cells: [null] })
    expect(buildIcCalendar({ tearsheets: { a: sheet('a') } }, '20')!.months[0].cells).toEqual([0.02])
  })

  it('reads null when the result states no calendar and skips factors without one', () => {
    expect(buildIcCalendar({}, '5')).toBeNull()
    expect(buildIcCalendar({ tearsheets: { a: { factor_name: 'a' } } }, '5')).toBeNull()
    const reading = buildIcCalendar({ tearsheets: { a: sheet('a'), b: { factor_name: 'b' } } }, '5')!
    expect(reading.factors).toEqual(['a'])
  })

  it('lists the latest sixty months and twelve years', () => {
    const months = Array.from({ length: 70 }, (_, i) => cell(`20${String(10 + Math.floor(i / 12)).padStart(2, '0')}-${String((i % 12) + 1).padStart(2, '0')}`, 0.01))
    const years = Array.from({ length: 20 }, (_, i) => year(2005 + i, 0.01))
    const reading = buildIcCalendar({ tearsheets: { a: { factor_name: 'a', horizons: { '1': { ic_calendar: { yearly: years, monthly: months } } } } } }, '1')!
    expect(reading.months).toHaveLength(60)
    expect(reading.years).toHaveLength(12)
    expect(reading.months.at(-1)!.period).toBe('2015-10')
  })
})

describe('cellShade', () => {
  it('deepens with the size of the IC and flips its colour with its sign', () => {
    expect(cellShade(null)).toBe('transparent')
    expect(cellShade(0)).toBe('transparent')
    expect(cellShade(0.02)).not.toBe(cellShade(-0.02))
    expect(cellShade(0.02)).not.toBe(cellShade(0.04))
    expect(cellShade(0.06)).toBe(cellShade(0.4))
  })
})
