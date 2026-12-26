import { describe, expect, it } from 'vitest'
import { recentRange } from '@/lib/date-range'

describe('recentRange', () => {
  it('runs from the same calendar day N years back to today', () => {
    expect(recentRange(3, new Date(2026, 11, 26))).toEqual({ start: '2023-12-26', end: '2026-12-26' })
    expect(recentRange(5, new Date(2026, 0, 2))).toEqual({ start: '2021-01-02', end: '2026-01-02' })
  })

  it('keeps a leap-day opening inside February', () => {
    expect(recentRange(5, new Date(2028, 1, 29))).toEqual({ start: '2023-02-28', end: '2028-02-29' })
    expect(recentRange(1, new Date(2028, 1, 29))).toEqual({ start: '2027-02-28', end: '2028-02-29' })
  })
})
