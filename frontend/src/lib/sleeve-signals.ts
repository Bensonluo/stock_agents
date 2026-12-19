/** What the attribution table states about a sleeve that named no target at some rebalances. */
export interface SleeveWithoutSignal {
  name: string
  /** Rebalances at which the sleeve named no target. */
  rebalances: number
  /** The first rebalance date at which it named one; `null` when it named none in the run. */
  firstDate: string | null
  /** How many of those rebalances each reason covers, as the backend names the reason. */
  reasons: Record<string, number>
}

// The most sleeves and the most other reasons a note lists.
export const MAX_LISTED_SLEEVES = 12
export const MAX_LISTED_REASONS = 4

const WARMUP_REASON = 'insufficient_history'

function isCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value > 0
}

function readReasons(raw: unknown): Record<string, number> | null {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return null
  const reasons: Record<string, number> = {}
  for (const [reason, count] of Object.entries(raw)) {
    if (!isCount(count)) return null
    reasons[reason] = count
  }
  return Object.keys(reasons).length > 0 ? reasons : null
}

/**
 * Reads the sleeves of an attribution table that named no target at least once, the one
 * that sat out most first and at most `MAX_LISTED_SLEEVES` of them. `null` when every
 * sleeve named a target or the table states it in a form that cannot be read.
 */
export function readSleevesWithoutSignal(raw: unknown): SleeveWithoutSignal[] | null {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return null
  const read: SleeveWithoutSignal[] = []
  for (const [name, sleeve] of Object.entries(raw)) {
    if (typeof sleeve !== 'object' || sleeve === null) continue
    const { rebalances_without_signal, first_signal_date, inactive_reasons } = sleeve as Record<
      string,
      unknown
    >
    if (rebalances_without_signal === undefined) continue
    if (!isCount(rebalances_without_signal)) return null
    if (first_signal_date !== null && typeof first_signal_date !== 'string') return null
    const reasons = readReasons(inactive_reasons)
    if (reasons === null) return null
    read.push({ name, rebalances: rebalances_without_signal, firstDate: first_signal_date, reasons })
  }
  if (read.length === 0) return null
  return read.sort((a, b) => b.rebalances - a.rebalances).slice(0, MAX_LISTED_SLEEVES)
}

function plural(n: number, noun: string): string {
  return `${n} ${noun}${n === 1 ? '' : 's'}`
}

/** Why the sleeve sat out: the warm-up in words, another reason as the backend names it. */
function reasonClause(reasons: Record<string, number>): string {
  const entries = Object.entries(reasons).sort((a, b) => b[1] - a[1])
  const warmup = entries
    .filter(([reason]) => reason === WARMUP_REASON)
    .reduce((sum, [, n]) => sum + n, 0)
  const others = entries.filter(([reason]) => reason !== WARMUP_REASON)
  const otherCount = others.reduce((sum, [, n]) => sum + n, 0)
  const clauses: string[] = []
  if (warmup > 0) {
    clauses.push(
      `short of the history its strategy needs at ${
        otherCount === 0 ? 'each' : warmup
      } of them`
    )
  }
  if (otherCount > 0) {
    const named = others.slice(0, MAX_LISTED_REASONS).map(([reason]) => reason)
    const rest = others.length - named.length
    const list = named.join(', ')
    const why = rest > 0 ? `${list}, and ${rest} more` : list
    clauses.push(
      `for other reasons at ${warmup === 0 ? 'each' : otherCount} of them (${why})`
    )
  }
  return clauses.join(' and ')
}

/** The lines of the note, empty when no sleeve sat out. */
export function sleeveSignalLines(sleeves: SleeveWithoutSignal[]): string[] {
  if (sleeves.length === 0) return []
  return [
    `Sleeves Without a Target · ${plural(sleeves.length, 'sleeve')}`,
    ...sleeves.map((s) => {
      const when =
        s.firstDate === null
          ? 'it named none in this run.'
          : `its first target came on ${s.firstDate}.`
      return `${s.name} named no target at ${plural(s.rebalances, 'rebalance')}, ${reasonClause(s.reasons)}; ${when}`
    }),
    'A sleeve without a target carries no weight, so its return and correlation cover the rest of the run.',
  ]
}
