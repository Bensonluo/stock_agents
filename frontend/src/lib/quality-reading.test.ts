import { describe, expect, it } from 'vitest'
import { qualityReading } from './quality-reading'

describe('qualityReading', () => {
  it('reads the revenue growth as a share and cash flow as a multiple', () => {
    expect(qualityReading({ status: 'available', revenue_cagr: 0.077, cfo_to_net_income: 1.0978 })).toEqual([
      { label: '营收复合增速', value: '7.7%' },
      { label: '经营现金流 / 净利润', value: '1.10' },
    ])
  })

  it('adds no row for a reading the result does not state', () => {
    expect(qualityReading({ status: 'available', cfo_to_net_income: 1.2 })).toEqual([
      { label: '经营现金流 / 净利润', value: '1.20' },
    ])
  })

  it('reads nothing when the quality block is unavailable or absent', () => {
    expect(qualityReading({ status: 'unavailable' })).toEqual([])
    expect(qualityReading(undefined)).toEqual([])
  })
})
