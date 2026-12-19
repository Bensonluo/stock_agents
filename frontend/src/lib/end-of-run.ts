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
  const title = `期末对照 · 目标仓位 ${pct(targetInvested)} · 实际持仓 ${pct(bookInvested)}`
  if (targetTraded === false) {
    return [
      title,
      '这次运行在目标要成交的那根 bar 之前就结束了:持仓是上一次调仓建立的,之后随价格漂移。模拟盘的实时信号读的是这个目标。',
    ]
  }
  if (targetTraded === true) {
    return [
      title,
      '目标是下单规则之前运行的最后一份目标;持仓是那次调仓在最后一个收盘时的实际持有,经过了漂移,不足一手的零头没有买入。',
    ]
  }
  return [title, '目标是下单规则之前运行的最后一份目标;持仓是最后一个收盘时的实际持有。']

}
