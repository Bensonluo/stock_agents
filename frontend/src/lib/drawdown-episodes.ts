/** The most episodes a result's table lists, whatever the payload carries. */
export const DRAWDOWN_EPISODES_MAX = 5

/** The sleeves an episode lists, the ones that moved the equity most. */
export const DRAWDOWN_SLEEVES_MAX = 6

export type DrawdownEpisode = {
  peak_date: string
  trough_date: string
  /** null while the run ends before the curve came back to its peak. */
  recovery_date: string | null
  depth: number
  bars_to_trough: number
  bars_to_recover: number | null
  /** [sleeve, what it added to the equity over the fall], largest loss first; */
  /** null when the result does not say which sleeves made the fall. */
  sleeve_contributions: [string, number][] | null
  /** the contributions added up: the sleeve book's own return over the fall; */
  /** null when the result states none. */
  sleeve_blend: number | null
}

type Raw = Record<string, unknown>

function readDate(value: unknown): string | null {
  return typeof value === 'string' && value.length > 0 ? value : null
}

function readCount(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1 ? value : null
}

function readSleeves(value: unknown): [string, number][] | null {
  if (!value || typeof value !== 'object') return null
  const entries = Object.entries(value).filter(
    (entry): entry is [string, number] => typeof entry[1] === 'number' && Number.isFinite(entry[1]),
  )
  if (entries.length === 0) return null
  return entries
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]) || a[0].localeCompare(b[0]))
    .slice(0, DRAWDOWN_SLEEVES_MAX)
    .sort((a, b) => a[1] - b[1])
}

function readBlend(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

/** How far the sleeve book's move over a fall sits from the equity's, when an
 *  episode's blend differs from its depth by more than a fifth of the depth:
 *  the widest such gap among the episodes; null when every one agrees. */
export function sleeveBlendGap(
  episodes: DrawdownEpisode[],
): { blend: number; depth: number } | null {
  const gaps = episodes.flatMap((e) => {
    if (e.sleeve_blend === null) return []
    const signedDepth = -e.depth
    const far = Math.abs(e.sleeve_blend - signedDepth) > 0.2 * e.depth
    return far ? [{ blend: e.sleeve_blend, depth: e.depth, size: Math.abs(e.sleeve_blend - signedDepth) }] : []
  })
  const widest = gaps.sort((a, b) => b.size - a.size)[0]
  return widest ? { blend: widest.blend, depth: widest.depth } : null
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
    sleeve_contributions: readSleeves(r.sleeve_contributions),
    sleeve_blend: readBlend(r.sleeve_blend),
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
