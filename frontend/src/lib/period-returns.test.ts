import { describe, expect, it } from 'vitest'

import { buildPeriodReturns, PERIOD_RETURN_MAX_YEARS } from './period-returns'

const at = (date: string, equity: number) => ({ date, equity })

describe('buildPeriodReturns', () => {
  it('reads each month from its last close against the close before the month', () => {
    const table = buildPeriodReturns([
      at('2024-01-02', 100),
      at('2024-01-15', 110),
      at('2024-01-31', 105),
      at('2024-02-15', 99),
      at('2024-03-29', 118.8),
    ])

    expect(table?.droppedYears).toBe(0)
    expect(table?.years).toHaveLength(1)
    const [january, february, march] = table?.years[0].months ?? []
    expect(january).toBeCloseTo(105 / 100 - 1, 10)
    expect(february).toBeCloseTo(99 / 105 - 1, 10)
    expect(march).toBeCloseTo(118.8 / 99 - 1, 10)
    expect(table?.years[0].months.slice(3)).toEqual(Array(9).fill(null))
    expect(table?.years[0].total).toBeCloseTo(0.188, 10)
  })

  it('compounds a year from the months the run touched', () => {
    const table = buildPeriodReturns([at('2023-11-01', 100), at('2023-12-29', 110), at('2024-12-31', 104.5)])

    expect(table?.years.map((y) => y.year)).toEqual([2023, 2024])
    expect(table?.years[0].total).toBeCloseTo(0.1, 10)
    expect(table?.years[1].total).toBeCloseTo(104.5 / 110 - 1, 10)
  })

  it('leaves a year between two traded years empty rather than reading zero', () => {
    const table = buildPeriodReturns([at('2022-06-01', 100), at('2024-06-28', 120)])

    expect(table?.years.map((y) => y.year)).toEqual([2022, 2024])
    expect(table?.years[1].total).toBeCloseTo(0.2, 10)
  })

  it('states nothing without a usable close, and reads one month against the first close', () => {
    expect(buildPeriodReturns([])).toBeNull()
    expect(buildPeriodReturns([at('bad-date', 100), at('2024-01-02', 0)])).toBeNull()
    expect(
      buildPeriodReturns([at('2024-01-02', 100), at('2024-01-03', 110)])?.years[0].months[0],
    ).toBeCloseTo(0.1, 10)
  })

  it('skips a bar whose equity cannot be read', () => {
    const table = buildPeriodReturns([
      at('2024-01-02', 100),
      at('2024-01-30', 110),
      at('2024-01-31', Number.NaN),
    ])

    expect(table?.years[0].months[0]).toBeCloseTo(0.1, 10)
  })

  it('lists the latest years and counts the ones it leaves out', () => {
    const points = Array.from({ length: 20 }, (_, i) => at(`${2001 + i}-06-28`, 100 * (i + 1)))
    const table = buildPeriodReturns(points)

    expect(table?.years).toHaveLength(PERIOD_RETURN_MAX_YEARS)
    expect(table?.droppedYears).toBe(5)
    expect(table?.years.at(-1)?.year).toBe(2020)
  })
})
