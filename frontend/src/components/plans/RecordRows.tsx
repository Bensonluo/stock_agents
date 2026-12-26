import { fieldNameZh, metricNameZh, metricValueReading, pairsReading } from '@/lib/compact-reading'

const isPlainObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

/**
 * A record as one row per field with its value read in words — the way a run page lists
 * parameters and metrics. A list of sentences is a list of lines.
 */
export function RecordRows({ value, empty = '未提供', metrics = false }: { value: unknown; empty?: string; metrics?: boolean }) {
  const nameOf = metrics ? metricNameZh : fieldNameZh
  if (value == null || value === '') return <p className="text-sm text-slate-700">{empty}</p>
  if (Array.isArray(value) && value.every((item) => ['string', 'number'].includes(typeof item))) {
    return <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">{value.map((item, i) => <li key={i}>{String(item)}</li>)}</ul>
  }
  if (isPlainObject(value)) {
    const entries = Object.entries(value)
    if (entries.length === 0) return <p className="text-sm text-slate-700">{empty}</p>
    return (
      <dl className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {entries.map(([field, inner]) => (
          <div key={field} className="rounded-lg border border-slate-200 bg-slate-50/60 px-3 py-2">
            <dt className="text-xs text-muted-foreground">{nameOf(field)}</dt>
            <dd className="text-sm text-slate-800 break-words">{metrics ? metricValueReading(field, inner) : pairsReading(inner)}</dd>
          </div>
        ))}
      </dl>
    )
  }
  return <p className="text-sm text-slate-700 break-words">{pairsReading(value)}</p>
}
