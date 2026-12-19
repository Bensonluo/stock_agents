import { describe, expect, it } from 'vitest'
import { buildExposure } from './exposure'

const point = (date: string, equity: number, cash: number) => ({ date, equity, cash })

describe('buildExposure', () => {
  it('reads the invested share as the share of equity not held in cash', () => {
    const reading = buildExposure([point('2024-01-02', 100, 20), point('2024-01-03', 110, 55), point('2024-01-04', 120, 0)])!
    expect(reading.points).toEqual([
      { date: '2024-01-02', invested: 0.8 },
      { date: '2024-01-03', invested: 0.5 },
      { date: '2024-01-04', invested: 1 },
    ])
    expect(reading.mean).toBeCloseTo(0.766667, 6)
    expect(reading.lowest).toEqual({ date: '2024-01-03', invested: 0.5 })
  })

  it('leaves out a mark with no equity or no cash stated', () => {
    const reading = buildExposure([
      point('2024-01-02', 100, 20),
      { date: '2024-01-03', equity: 0, cash: 0 },
      { date: '2024-01-04', equity: 120 },
    ])!
    expect(reading.points).toHaveLength(1)
  })

  it('reads null when no mark can be read', () => {
    expect(buildExposure([])).toBeNull()
    expect(buildExposure([{ date: '2024-01-02', equity: Number.NaN, cash: 1 }])).toBeNull()
  })
})

describe('buildExposure with the first target date', () => {
  const points = [
    point('2024-01-02', 100, 100),
    point('2024-01-03', 100, 100),
    point('2024-01-04', 100, 50),
    point('2024-01-05', 100, 25),
  ]

  it('reads the bars before the first target as all cash and the mean after it', () => {
    const reading = buildExposure(points, '2024-01-04')!
    expect(reading.sinceFirstTarget).toEqual({ date: '2024-01-04', barsBefore: 2, meanAfter: 0.625 })
  })

  it('states no split when no first target is named or none of the marks falls after it', () => {
    expect(buildExposure(points, null)!.sinceFirstTarget).toBeNull()
    expect(buildExposure(points, '2024-02-01')!.sinceFirstTarget).toBeNull()
    expect(buildExposure(points, '2024-01-02')!.sinceFirstTarget).toEqual({
      date: '2024-01-02',
      barsBefore: 0,
      meanAfter: 0.3125,
    })
  })
})
