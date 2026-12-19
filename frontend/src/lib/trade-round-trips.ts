// The trades of a single-symbol backtest paired into round trips: each entry with the
// exit that closes it, so a run reads as what it held and for how long rather than as
// a flat list of fills. The latest trips are the ones listed; the count of all is kept.

/** The round trips a result lists; the ones before them are counted, not shown. */
export const TRADES_SHOWN = 50

export interface RoundTrip {
  entryDate: string
  /** Null while the position is still open at the last bar. */
  exitDate: string | null
  entryPrice: number
  exitPrice: number | null
  /** The exit fill's profit and loss; null while the position is open. */
  pnl: number | null
  /** The shares the round trip held; null when the fills do not state it. */
  shares: number | null
  /** The exit's return on what the entry tied up, in percent; null when not stated. */
  returnPct: number | null
  /** The bars the position was held through; null when the fills do not state it. */
  barsHeld: number | null
  /** How far price rose while it was held, off the entry open, in percent; null when not stated. */
  runUpPct: number | null
  /** How far price fell while it was held, signed (zero or negative); null when not stated. */
  drawdownPct: number | null
  /** True when the exit was the run's closing liquidation rather than a signal. */
  closedAtEnd: boolean
}

const finite = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) ? value : null

const day = (value: unknown): string | null =>
  typeof value === 'string' ? value.slice(0, 10) : null

export function buildRoundTrips(trades: unknown): RoundTrip[] {
  return pairRoundTrips(trades).slice(-TRADES_SHOWN).reverse()
}

/** Every round trip the run started, oldest first; the ones listed are the latest. */
export function pairRoundTrips(trades: unknown): RoundTrip[] {
  if (!Array.isArray(trades)) return []
  const trips: RoundTrip[] = []
  let open: RoundTrip | null = null
  for (const raw of trades) {
    const fill = raw as Record<string, unknown>
    if (fill?.action === 'buy') {
      const entryPrice = fill.price
      const entryDate = day(fill.date)
      if (open === null && typeof entryPrice === 'number' && entryDate !== null) {
        open = {
          entryDate,
          exitDate: null,
          entryPrice,
          exitPrice: null,
          pnl: null,
          shares: finite(fill.shares),
          returnPct: null,
          barsHeld: null,
          runUpPct: null,
          drawdownPct: null,
          closedAtEnd: false,
        }
      }
    } else if (fill?.action === 'sell' && open !== null) {
      open.exitDate = day(fill.date)
      open.exitPrice = typeof fill.price === 'number' ? fill.price : null
      open.pnl = typeof fill.pnl === 'number' && Number.isFinite(fill.pnl) ? fill.pnl : null
      open.closedAtEnd = fill.liquidated_at_end === true
      open.returnPct = finite(fill.return_pct)
      open.barsHeld = finite(fill.bars_held)
      open.runUpPct = finite(fill.run_up_pct)
      open.drawdownPct = finite(fill.drawdown_pct)
      trips.push(open)
      open = null
    }
  }
  if (open !== null) trips.push(open)
  return trips
}

/** The table's caption: what is listed and, past the cap, how many round trips the run had. */
export function roundTripLine(shown: RoundTrip[], total: number): string {
  if (total <= shown.length) return `Trades · ${total} round trip${total === 1 ? '' : 's'}`
  return `Trades · latest ${shown.length} of ${total} round trips`
}
