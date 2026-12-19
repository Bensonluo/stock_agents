// The audit of a load's bars, as app/quant/data/bar_audit.py writes it: prices the board's
// daily price limit forbids, which are not moves the market made.

/** One bar with a price outside its board's band, in the words the report states it. */
export interface BarAuditExample {
  symbol: string
  date: string
  field: string
  movePct: number
  limitPct: number
}

/** What the audit found; null when the load states no audit, or none that reads. */
export interface BarAuditReading {
  beyondLimit: number
  symbols: number
  examples: BarAuditExample[]
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

/** The bars of a load that lie outside their board's daily limit; null when the load states none. */
export function readBarAudit(raw: unknown): BarAuditReading | null {
  if (!isObject(raw)) return null
  const beyondLimit = raw.beyond_limit
  const symbols = raw.symbols
  if (!isFiniteNumber(beyondLimit) || !isFiniteNumber(symbols) || beyondLimit <= 0 || symbols <= 0) {
    return null
  }
  const examples = Array.isArray(raw.examples)
    ? raw.examples.flatMap((item: unknown): BarAuditExample[] => {
        if (
          !isObject(item) ||
          typeof item.symbol !== 'string' ||
          typeof item.date !== 'string' ||
          typeof item.field !== 'string' ||
          !isFiniteNumber(item.move_pct) ||
          !isFiniteNumber(item.limit_pct)
        ) {
          return []
        }
        return [
          {
            symbol: item.symbol,
            date: item.date,
            field: item.field,
            movePct: item.move_pct,
            limitPct: item.limit_pct,
          },
        ]
      })
    : []
  return { beyondLimit, symbols, examples }
}
