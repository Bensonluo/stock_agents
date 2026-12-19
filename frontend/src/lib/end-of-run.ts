// What a backtest result states about the run's end: the target its last schedule row
// named, and the book the account held at the last close. They are two quantities —
// weights drift between rebalances and whole lots keep part of a target out — and the
// result carries both (`latest_target`, `latest_weights`).

// A gap below this, in share points, leaves nothing worth a note.
export const MIN_END_GAP = 1

/** The two totals of a run's end, as shares of equity. */
export interface EndOfRunReading {
  targetInvested: number
  bookInvested: number
  // Whether the run had a bar left to trade the last target on. null when the result
  // does not say: it was written before the field existed.
  targetTraded: boolean | null
}

function isRecord(raw: unknown): raw is Record<string, unknown> {
  return typeof raw === 'object' && raw !== null && !Array.isArray(raw)
}

/** The total of a weights map, or null when it does not read: a finite share from 0 to 1 per name. */
function invested(raw: unknown): number | null {
  if (!isRecord(raw)) return null
  let total = 0
  for (const value of Object.values(raw)) {
    if (typeof value !== 'number' || !Number.isFinite(value) || value < 0 || value > 1) return null
    total += value
  }
  // Rounding on each name can carry the total a little past one.
  return total > 1 && total < 1.001 ? 1 : total
}

/**
 * The two totals, or null when the result states no target (a result from before it
 * existed) or one of the two does not read, and when they are less than `MIN_END_GAP`
 * points apart: then the book says the target and there is nothing to add.
 *
 * `latest_target_executed` names which of two gaps it is. A schedule's last row is
 * usually the panel's last bar, so the run ended before the rebalance that target is
 * for, and the book is the one the rebalance before built. Without it nothing is
 * claimed about which.
 */
export function readEndOfRun(result: unknown): EndOfRunReading | null {
  if (!isRecord(result)) return null
  const targetInvested = invested(result.latest_target)
  const bookInvested = invested(result.latest_weights)
  if (targetInvested === null || bookInvested === null) return null
  if (Math.abs(targetInvested - bookInvested) * 100 < MIN_END_GAP) return null
  const traded = result.latest_target_executed
  const targetTraded = typeof traded === 'boolean' ? traded : null
  return { targetInvested, bookInvested, targetTraded }
}

function pct(share: number): string {
  return `${Math.round(share * 100)}%`
}

/** The lines of the note: the two totals, then what tells them apart. */
export function endOfRunLines(reading: EndOfRunReading): string[] {
  const { targetInvested, bookInvested, targetTraded } = reading
  const title = `End of Run · Target ${pct(targetInvested)} invested · Book ${pct(bookInvested)} held`
  if (targetTraded === false) {
    return [
      title,
      'The run ended before the bar this target trades on: the book is the one the rebalance before ' +
        'built, after drift. A paper desk’s live signal reads this target.',
    ]
  }
  if (targetTraded === true) {
    return [
      title,
      'The target is the run’s last row before the order rules; the book is what that rebalance left ' +
        'the account holding at the last close, after drift and the whole lots that kept part of it out.',
    ]
  }
  return [title, 'The target is the run’s last row before the order rules; the book is what the account held at the last close.']
}
