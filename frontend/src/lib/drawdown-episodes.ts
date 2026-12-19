/** The most episodes a result's table lists, whatever the payload carries. */
export const DRAWDOWN_EPISODES_MAX = 5

export type DrawdownEpisode = {
  peak_date: string
  trough_date: string
  /** null while the run ends before the curve came back to its peak. */
  recovery_date: string | null
  depth: number
  bars_to_trough: number
  bars_to_recover: number | null
}

type Raw = Record<string, unknown>

function readDate(value: unknown): string | null {
  return typeof value === 'string' && value.length > 0 ? value : null
}

function readCount(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1 ? value : null
}

function readOne(row: unknown): DrawdownEpisode | null {
  if (!row || typeof row !== 'object') return null
  const r = row as Raw
  const depth = r.depth
  if (typeof depth !== 'number' || !Number.isFinite(depth) || depth < 0 || depth > 1) return null
  const peak = readDate(r.peak_date)
  const trough = readDate(r.trough_date)
  const toTrough = readCount(r.bars_to_trough)
  if (!peak || !trough || !toTrough) return null
  const recovered = readDate(r.recovery_date)
  const toRecover = readCount(r.bars_to_recover)
  return {
    peak_date: peak,
    trough_date: trough,
    recovery_date: recovered,
    depth,
    bars_to_trough: toTrough,
    bars_to_recover: recovered ? toRecover : null,
  }
}

/**
 * Reads the deepest drawdown episodes a backtest result states, in the order
 * it lists them and at most DRAWDOWN_EPISODES_MAX; null when it states none.
 */
export function readDrawdownEpisodes(payload: unknown): DrawdownEpisode[] | null {
  if (!Array.isArray(payload)) return null
  const episodes = payload.slice(0, DRAWDOWN_EPISODES_MAX).map(readOne).filter((e) => e !== null)
  return episodes.length > 0 ? episodes : null
}
