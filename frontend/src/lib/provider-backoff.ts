// The provider back-off's report, as the backend writes it: `backoff` in
// GET /api/monitoring/data-sources, and `data_meta.provider_backoff` on a research
// response or in a rebalance's signal_meta. The registry lives in the backend
// process, so a monitoring snapshot counts every attempt skipped since the process
// started, while a panel's block counts only what that one load skipped.

export type BackoffState = 'closed' | 'probing' | 'paused'

export interface ProviderBackoffRow {
  state: BackoffState
  // When the pause ends, as wall-clock time with its offset; null while probing or closed.
  paused_until: string | null
  cooldown_seconds: number
  consecutive_failures: number
  escalations: number
  skipped: number
}

// What a leg means to a reader: held by a pause, held for one probe call, or open
// again after a pause.
export type BackoffLegView = 'paused' | 'probing' | 'reopened'

export interface BackoffLeg {
  name: string
  view: BackoffLegView
  skipped: number
  escalations: number
  pausedUntil: string | null
}

const STATES: ReadonlyArray<string> = ['closed', 'probing', 'paused']

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0
}

// What the views read of a row; the whole row is checked all the same.
type LegFields = Pick<ProviderBackoffRow, 'state' | 'paused_until' | 'escalations' | 'skipped'>

/** The fields a view reads of one row, or null when a field is missing or of another kind. */
function readLeg(raw: unknown): LegFields | null {
  if (!isObject(raw) || typeof raw.state !== 'string' || !STATES.includes(raw.state)) {
    return null
  }
  const { paused_until, cooldown_seconds, consecutive_failures, escalations, skipped } = raw
  if (paused_until !== null && typeof paused_until !== 'string') return null
  if (!isCount(cooldown_seconds) || !isCount(consecutive_failures)) return null
  if (!isCount(escalations) || !isCount(skipped)) return null
  return { state: raw.state as BackoffState, paused_until, escalations, skipped }
}

/** True while the back-off still keeps a leg from being called. */
export function isHeld(leg: BackoffLeg): boolean {
  return leg.view !== 'reopened'
}

function byName(a: BackoffLeg, b: BackoffLeg): number {
  return a.name < b.name ? -1 : a.name > b.name ? 1 : 0
}

/**
 * The legs of a back-off report: a held leg comes first, and inside each group by
 * name. A row that does not read as the report's shape is left out rather than
 * shown half-read. The list is the handful of legs the history chain names, so it
 * is not capped.
 */
export function backoffLegs(backoff: unknown): BackoffLeg[] {
  if (!isObject(backoff)) return []
  const legs: BackoffLeg[] = []
  for (const [name, raw] of Object.entries(backoff)) {
    const fields = readLeg(raw)
    if (fields === null) continue
    legs.push({
      name,
      view: fields.state === 'closed' ? 'reopened' : fields.state,
      skipped: fields.skipped,
      escalations: fields.escalations,
      pausedUntil: fields.paused_until,
    })
  }
  return legs.sort((a, b) => Number(isHeld(b)) - Number(isHeld(a)) || byName(a, b))
}

/**
 * Seconds from `now` (a timestamp in milliseconds) to a pause's deadline; negative
 * once it has passed. Null without a deadline, or with one that is not a date.
 */
export function secondsUntil(pausedUntil: string | null, now: number): number | null {
  if (pausedUntil === null) return null
  const deadline = Date.parse(pausedUntil)
  return Number.isNaN(deadline) ? null : (deadline - now) / 1000
}

/** The back-off block a rebalance's report carries in its signal metadata, if it carries one. */
export function backoffInSignalMeta(signalMeta: Record<string, unknown> | null | undefined): unknown {
  const dataMeta = signalMeta?.data_meta
  if (typeof dataMeta !== 'object' || dataMeta === null) return null
  return (dataMeta as Record<string, unknown>).provider_backoff
}
