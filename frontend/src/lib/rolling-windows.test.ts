import { describe, expect, it } from 'vitest'

import {
  readRollingQuarter,
  readRollingYear,
  rollingReading,
} from './rolling-windows'
import { extremeReading, readRollingExtremes, type RollingMetrics } from './rolling-extremes'

describe('rolling windows reading', () => {
  it('reads the share and the count for each window length', () => {
    const metrics = {
      rolling_windows_63: 181,
      rolling_positive_share_63: 0.618785,
      rolling_windows_252: 0,
      rolling_positive_share_252: null,
    }

    expect(readRollingQuarter(metrics)).toEqual({ bars: 63, share: 0.618785, windows: 181 })
    expect(readRollingYear(metrics)).toBeNull()
    expect(rollingReading(readRollingQuarter(metrics))).toBe('61.9% of 181')
    expect(rollingReading(readRollingYear(metrics))).toBe('—')
  })

  it('reads nothing from a result that states no windows', () => {
    expect(readRollingQuarter({})).toBeNull()
    expect(readRollingQuarter({ rolling_windows_63: 3, rolling_positive_share_63: 1.4 })).toBeNull()
    expect(readRollingQuarter({ rolling_windows_63: -2, rolling_positive_share_63: 0.5 })).toBeNull()
  })
})

describe('the best and the worst rolling window', () => {
  const metrics: RollingMetrics = {
    rolling_extremes: {
      '63': { best: 0.061, best_end: '2024-03-28', worst: -0.0423, worst_end: '2024-06-14' },
      '252': { best: 0.2, best_end: null, worst: -0.1, worst_end: null },
    },
  }

  it('reads each length with the day its extreme ended on', () => {
    expect(readRollingExtremes(metrics, 63)).toEqual({
      best: 0.061,
      bestEnd: '2024-03-28',
      worst: -0.0423,
      worstEnd: '2024-06-14',
    })
    expect(extremeReading(readRollingExtremes(metrics, 63), 'best')).toBe('+6.10% (2024-03-28)')
    expect(extremeReading(readRollingExtremes(metrics, 63), 'worst')).toBe('-4.23% (2024-06-14)')
  })

  it('states the return alone when the run carries no dates', () => {
    expect(extremeReading(readRollingExtremes(metrics, 252), 'best')).toBe('+20.00%')
    expect(extremeReading(readRollingExtremes(metrics, 252), 'worst')).toBe('-10.00%')
  })

  it('reads nothing from a result that states no extreme', () => {
    expect(readRollingExtremes({}, 63)).toBeNull()
    expect(readRollingExtremes({ rolling_extremes: { '63': null } }, 63)).toBeNull()
    expect(readRollingExtremes({ rolling_extremes: { '63': { best: 0.1, worst: 'x' } } }, 63)).toBeNull()
    expect(extremeReading(null, 'best')).toBe('—')
  })
})
