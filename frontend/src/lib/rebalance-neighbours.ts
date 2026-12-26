// What a backtest result states about the same run at the other rebalance frequencies,
// when the request asked for it (`rebalance_neighbours`). A Sharpe ratio read at one
// frequency alone cannot say whether the choice of frequency carried it.

export type RebalanceFrequency = 'daily' | 'weekly' | 'biweekly' | 'monthly'

const FREQUENCIES: readonly RebalanceFrequency[] = ['daily', 'weekly', 'biweekly', 'monthly']

const LABELS: Record<RebalanceFrequency, string> = {
  daily: '每日',
  weekly: '每周',
  biweekly: '双周',
  monthly: '每月',
}

function isFrequency(raw: unknown): raw is RebalanceFrequency {
  return typeof raw === 'string' && (FREQUENCIES as readonly string[]).includes(raw)
}

/** One frequency's reading: the Sharpe ratio and the total return, as shares of the starting equity. */
export interface RebalanceNeighbourRow {
  frequency: RebalanceFrequency
  sharpe: number
  totalReturn: number
}

export interface RebalanceNeighboursReading {
  run: RebalanceFrequency
  // The run's own frequency first, then the others. A row whose numbers do not read is left out.
  rows: RebalanceNeighbourRow[]
}

/**
 * The reading, or null when the result states none (the request did not ask), names a
 * run outside the four frequencies, or reads no row for the run itself.
 */
export function readRebalanceNeighbours(result: unknown): RebalanceNeighboursReading | null {
  if (typeof result !== 'object' || result === null) return null
  const raw = (result as { rebalance_neighbours?: unknown }).rebalance_neighbours
  if (typeof raw !== 'object' || raw === null) return null
  const { run, rows } = raw as { run?: unknown; rows?: unknown }
  if (!isFrequency(run) || !Array.isArray(rows)) return null
  const read: RebalanceNeighbourRow[] = []
  for (const entry of rows.slice(0, FREQUENCIES.length)) {
    if (typeof entry !== 'object' || entry === null) continue
    const { rebalance_freq, sharpe, total_return } = entry as Record<string, unknown>
    if (!isFrequency(rebalance_freq)) continue
    if (typeof sharpe !== 'number' || !Number.isFinite(sharpe)) continue
    if (typeof total_return !== 'number' || !Number.isFinite(total_return)) continue
    read.push({ frequency: rebalance_freq, sharpe, totalReturn: total_return })
  }
  if (!read.some((row) => row.frequency === run)) return null
  return { run, rows: read }
}

function sharpeText(value: number): string {
  return value.toFixed(2)
}

export function rebalanceNeighbourLabel(frequency: RebalanceFrequency): string {
  return LABELS[frequency]
}

/** The one-line title of the note. */
export function rebalanceNeighboursTitle(reading: RebalanceNeighboursReading): string {
  return `调仓频率对照 · 本次为${LABELS[reading.run]}`
}

/**
 * The line under the table: where this run's Sharpe sits among the frequencies read.
 * Nothing is called good or bad; the range and the run's place in it are stated.
 */
export function rebalanceNeighboursVerdict(reading: RebalanceNeighboursReading): string {
  const own = reading.rows.find((row) => row.frequency === reading.run)
  if (!own) return ''
  const sorted = [...reading.rows].sort((a, b) => a.sharpe - b.sharpe)
  const low = sorted[0]
  const high = sorted[sorted.length - 1]
  const others = reading.rows.filter((row) => row.frequency !== reading.run)
  if (others.length === 0) return `只读出了这一个调仓频率。`
  const range =
    low.frequency === high.frequency
      ? ''
      : `夏普比率从 ${sharpeText(low.sharpe)}（${LABELS[low.frequency]}）到 ${sharpeText(high.sharpe)}（${LABELS[high.frequency]}）。`
  const place =
    high.frequency === reading.run
      ? `本次的 ${sharpeText(own.sharpe)} 是其中较高的。`
      : low.frequency === reading.run
        ? `本次的 ${sharpeText(own.sharpe)} 是其中较低的。`
        : `本次的 ${sharpeText(own.sharpe)} 落在两者之间。`
  return [range, place].filter(Boolean).join('')
}
