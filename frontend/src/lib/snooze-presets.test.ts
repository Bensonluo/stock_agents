import { describe, expect, it } from 'vitest'
import { snoozeAt, toLocalInput } from './snooze-presets'

describe('snooze presets', () => {
  it('names tomorrow morning at nine, in the field\'s own text', () => {
    expect(snoozeAt('tomorrow', new Date(2026, 11, 26, 15, 30))).toBe('2026-12-27T09:00')
  })
  it('names the next Monday for a week day, and the Monday after for a Sunday', () => {
    // 2026-12-26 is a Saturday; 2026-12-28 is the Monday after it.
    expect(snoozeAt('next_week', new Date(2026, 11, 26))).toBe('2026-12-28T09:00')
    expect(snoozeAt('next_week', new Date(2026, 11, 27))).toBe('2026-12-28T09:00')
    // A Monday reads the Monday after, not the day it already is.
    expect(snoozeAt('next_week', new Date(2026, 11, 28))).toBe('2027-01-04T09:00')
  })
  it('reads a week later at nine', () => {
    expect(snoozeAt('week', new Date(2026, 11, 26, 23, 59))).toBe('2027-01-02T09:00')
    expect(toLocalInput(new Date(2026, 0, 5, 7, 4))).toBe('2026-01-05T07:04')
  })
})
