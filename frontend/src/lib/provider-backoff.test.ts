import { describe, expect, it } from 'vitest'
import {
  backoffInSignalMeta,
  backoffLegs,
  isHeld,
  secondsUntil,
  type ProviderBackoffRow,
} from './provider-backoff'

// One row as the backend's snapshot writes it: the deadline is wall-clock time with
// its offset, and the counters are per process.
function row(overrides: Partial<ProviderBackoffRow> = {}): ProviderBackoffRow {
  return {
    state: 'paused',
    paused_until: '2026-12-05T08:04:00+08:00',
    cooldown_seconds: 300,
    consecutive_failures: 3,
    escalations: 0,
    skipped: 12,
    ...overrides,
  }
}

describe('backoffLegs', () => {
  it('is empty without a report', () => {
    for (const absent of [null, undefined, {}, 'yfinance-hist', 7, [row()]]) {
      expect(backoffLegs(absent)).toEqual([])
    }
  })

  it('names each leg, how the back-off holds it, and how many attempts it skipped', () => {
    expect(backoffLegs({ 'yfinance-hist': row({ skipped: 147, escalations: 2 }) })).toEqual([
      {
        name: 'yfinance-hist',
        view: 'paused',
        skipped: 147,
        escalations: 2,
        pausedUntil: '2026-12-05T08:04:00+08:00',
      },
    ])
  })

  it('reads a closed leg as open again, keeping what it skipped while it was held', () => {
    const [leg] = backoffLegs({ 'yfinance-hist': row({ state: 'closed', paused_until: null, skipped: 3 }) })

    expect(leg).toEqual({
      name: 'yfinance-hist',
      view: 'reopened',
      skipped: 3,
      escalations: 0,
      pausedUntil: null,
    })
    expect(isHeld(leg!)).toBe(false)
  })

  it('reads a probing leg as held', () => {
    const [leg] = backoffLegs({ 'akshare-cn-hist': row({ state: 'probing', paused_until: null }) })

    expect(leg?.view).toBe('probing')
    expect(leg?.pausedUntil).toBeNull()
    expect(isHeld(leg!)).toBe(true)
  })

  it('lists the held legs before the open ones, by name inside each group', () => {
    const names = backoffLegs({
      'yfinance-hist': row({ state: 'closed', paused_until: null }),
      'em-news-cn': row({ state: 'probing', paused_until: null }),
      'akshare-cn-hist': row(),
      'tencent-cn-hist': row({ state: 'closed', paused_until: null }),
    }).map((leg) => leg.name)

    expect(names).toEqual(['akshare-cn-hist', 'em-news-cn', 'tencent-cn-hist', 'yfinance-hist'])
  })

  it('leaves out a row it cannot read, and keeps the rest of the report', () => {
    const unreadable: unknown[] = [
      null,
      'paused',
      { ...row(), skipped: undefined },
      { ...row(), skipped: '12' },
      { ...row(), skipped: -1 },
      { ...row(), skipped: Number.POSITIVE_INFINITY },
      { ...row(), escalations: Number.NaN },
      { ...row(), cooldown_seconds: '300' },
      { ...row(), consecutive_failures: '3' },
      { ...row(), paused_until: 1_797_000_000_000 },
      { ...row(), state: 'half-open' },
      { ...row(), state: undefined },
      { state: 'paused' },
    ]
    unreadable.forEach((broken, index) => {
      const legs = backoffLegs({ 'yfinance-hist': broken, 'akshare-cn-hist': row() })

      expect(legs.map((leg) => leg.name)).toEqual(['akshare-cn-hist'])
      expect(legs[0]?.skipped).toBe(12)
      // The message names the bad row, so a failure says which one it was.
      expect(legs, `unreadable row #${index}`).toHaveLength(1)
    })
  })
})

describe('isHeld', () => {
  it('is true for a paused or a probing leg and false for an open one', () => {
    const base = { name: 'yfinance-hist', skipped: 1, escalations: 0, pausedUntil: null }

    expect(isHeld({ ...base, view: 'paused' })).toBe(true)
    expect(isHeld({ ...base, view: 'probing' })).toBe(true)
    expect(isHeld({ ...base, view: 'reopened' })).toBe(false)
  })
})

describe('secondsUntil', () => {
  const NOON_UTC = Date.parse('2026-12-05T00:00:00Z')

  it('is null without a deadline, or with one it cannot read', () => {
    expect(secondsUntil(null, NOON_UTC)).toBeNull()
    expect(secondsUntil('', NOON_UTC)).toBeNull()
    expect(secondsUntil('not a timestamp', NOON_UTC)).toBeNull()
  })

  it('counts down to a deadline still ahead', () => {
    expect(secondsUntil('2026-12-05T00:04:00Z', NOON_UTC)).toBe(240)
  })

  it('goes negative once the deadline has passed', () => {
    expect(secondsUntil('2026-12-05T00:00:00Z', NOON_UTC + 30_000)).toBe(-30)
  })

  it('reads the offset the server wrote its deadline with', () => {
    // The same instant as the countdown above, written in the server's own zone.
    expect(secondsUntil('2026-12-05T08:04:00+08:00', NOON_UTC)).toBe(240)
    expect(secondsUntil('2026-12-04T19:04:00-05:00', NOON_UTC)).toBe(240)
  })
})

describe('backoffInSignalMeta', () => {
  const backoff = { 'yfinance-hist': row() }

  it('reads the block out of a rebalance report', () => {
    expect(backoffInSignalMeta({ data_meta: { provider_backoff: backoff } })).toBe(backoff)
  })

  it('is null without a report, without its data section, or with one that is not an object', () => {
    expect(backoffInSignalMeta(null)).toBeNull()
    expect(backoffInSignalMeta(undefined)).toBeNull()
    expect(backoffInSignalMeta({})).toBeNull()
    expect(backoffInSignalMeta({ data_meta: null })).toBeNull()
    expect(backoffInSignalMeta({ data_meta: 'cn_csi300_index' })).toBeNull()
  })
})
