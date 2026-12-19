import { describe, expect, it } from 'vitest'

import { readRollingQuarter, readRollingYear, rollingReading } from './rolling-windows'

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
