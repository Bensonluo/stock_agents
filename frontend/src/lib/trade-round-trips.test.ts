import { describe, expect, it } from 'vitest'

import { buildRoundTrips, roundTripLine, TRADES_SHOWN } from './trade-round-trips'

const buy = (date: string, price: number) => ({ action: 'buy', date, price, cost: 1.0 })
const sell = (date: string, price: number, pnl: number, extra = {}) => ({
  action: 'sell',
  date,
  price,
  cost: 1.0,
  pnl,
  ...extra,
})

describe('buildRoundTrips', () => {
  it('pairs each entry with the exit that closes it', () => {
    const trips = buildRoundTrips([buy('2024-07-26 00:00:00', 79.11), sell('2025-07-11 00:00:00', 130.63, 6488.94, { liquidated_at_end: true })])
    expect(trips).toEqual([
      {
        entryDate: '2024-07-26',
        exitDate: '2025-07-11',
        entryPrice: 79.11,
        exitPrice: 130.63,
        pnl: 6488.94,
        shares: null,
        returnPct: null,
        barsHeld: null,
        runUpPct: null,
        drawdownPct: null,
        closedAtEnd: true,
      },
    ])
  })

  it('reads the size and the return of a round trip when the fills state them', () => {
    const trips = buildRoundTrips([
      { ...buy('2024-07-26 00:00:00', 79.11), shares: 126.05 },
      { ...sell('2025-07-11 00:00:00', 130.63, 6488.94), shares: 126.05, return_pct: 65.0 },
      { ...buy('2024-08-01 00:00:00', 80.0), shares: 'many' },
      { ...sell('2025-08-01 00:00:00', 81.0, 50.0), shares: 3, return_pct: 'n/a' },
    ])
    expect(trips.map((t) => [t.shares, t.returnPct])).toEqual([
      [null, null],
      [126.05, 65.0],
    ])
  })

  it('reads the bars held and the price excursions when the fills state them', () => {
    const trips = buildRoundTrips([
      {
        ...sell('2025-07-11 00:00:00', 130.63, 6488.94),
        bars_held: 241,
        run_up_pct: 72.5,
        drawdown_pct: -8.25,
      },
      { ...sell('2025-08-01 00:00:00', 81.0, 50.0), bars_held: 'long', run_up_pct: null, drawdown_pct: 'n/a' },
    ].flatMap((exit) => [buy(exit.date, 80), exit]))
    expect(trips.map((t) => [t.barsHeld, t.runUpPct, t.drawdownPct])).toEqual([
      [null, null, null],
      [241, 72.5, -8.25],
    ])
  })

  it('leaves a position still open at the last bar without an exit', () => {
    const trips = buildRoundTrips([buy('2024-07-26 00:00:00', 79.11)])
    expect(trips).toEqual([
      { entryDate: '2024-07-26', exitDate: null, entryPrice: 79.11, exitPrice: null, pnl: null, shares: null, returnPct: null, barsHeld: null, runUpPct: null, drawdownPct: null, closedAtEnd: false },
    ])
  })

  it('keeps the open entry when another entry arrives before an exit', () => {
    const trips = buildRoundTrips([buy('2024-07-26 00:00:00', 79.11), buy('2024-08-01 00:00:00', 70), sell('2024-09-01 00:00:00', 90, 20)])
    expect(trips).toEqual([
      { entryDate: '2024-07-26', exitDate: '2024-09-01', entryPrice: 79.11, exitPrice: 90, pnl: 20, shares: null, returnPct: null, barsHeld: null, runUpPct: null, drawdownPct: null, closedAtEnd: false },
    ])
  })

  it('reads nothing from a run without a stated entry', () => {
    expect(buildRoundTrips(undefined)).toEqual([])
    expect(buildRoundTrips('none')).toEqual([])
    expect(buildRoundTrips([sell('2024-07-26 00:00:00', 79.11, 1)])).toEqual([])
  })

  it('lists the latest trades first and names how many are left out', () => {
    const trades = Array.from({ length: TRADES_SHOWN + 7 }, (_, i) => [
      buy(`2024-01-0${(i % 9) + 1} 00:00:00`, 10 + i),
      sell(`2024-02-0${(i % 9) + 1} 00:00:00`, 11 + i, 100 + i),
    ]).flat()
    const trips = buildRoundTrips(trades)
    expect(trips).toHaveLength(TRADES_SHOWN)
    expect(trips[0].pnl).toBe(100 + TRADES_SHOWN + 6)
    expect(roundTripLine(trips, trades.length / 2)).toBe(
      `Trades · latest ${TRADES_SHOWN} of ${TRADES_SHOWN + 7} round trips`,
    )
    expect(roundTripLine(trips.slice(0, 3), 3)).toBe('Trades · 3 round trips')
  })
})
