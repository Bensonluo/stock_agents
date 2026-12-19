import { keyAsName, type SleeveNamer } from './sleeve-names'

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
    clauses.push(`其中${otherCount === 0 ? '每次' : ` ${warmup} 次`}是它需要的历史长度还不够`)
  }
  if (otherCount > 0) {
    const named = others.slice(0, MAX_LISTED_REASONS).map(([reason]) => reason)
    const rest = others.length - named.length
    const list = rest > 0 ? `${named.join('、')} 等 ${others.length} 个` : named.join('、')
    clauses.push(`其中${warmup === 0 ? '每次' : ` ${otherCount} 次`}是其他原因(${list})`)
  }
  return clauses.length === 2 ? `${clauses[0]},其中${clauses[1].slice('其中'.length)}` : clauses.join('')

}

/** The lines of the note, empty when no sleeve sat out. */
export function sleeveSignalLines(
  sleeves: SleeveWithoutSignal[],
  nameOf: SleeveNamer = keyAsName,
): string[] {
  if (sleeves.length === 0) return []
  return [
    `没出目标的策略 · ${sleeves.length} 个`,
    ...sleeves.map((s) => {
      const when =
        s.firstDate === null
          ? '这次运行里它一次也没有给出目标。'
          : `它首次给出目标是 ${s.firstDate}。`
      return `${nameOf(s.name)} 有 ${s.rebalances} 次调仓没有给出目标,${reasonClause(s.reasons)};${when}`
    }),
    '没出目标的策略不占仓位,所以它的收益和相关性只覆盖这次运行的其余部分。',
  ]
}
