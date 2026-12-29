import { formatCurrency } from '@/lib/format'

export type Evidence = {
  ref: string; metric: string; value: number; unit: string; as_of: string; source: string
  source_ref: string; basis: string | null; quality: string; period: string | null
  scope: string | null; formula_version: string | null
}
export type ReadingItem = {
  market: string | null; currency: string | null; price: number | null; as_of: string | null
  audit: 'pass' | 'unknown' | 'warnings' | 'blocked'; available: boolean
  decision_status: string | null; action: string | null; strength: number | null
  counter: string | null; condition: string | null; evidence: Evidence[]; gaps: string[]
}
export type Reading = {
  thread_id: string; version: string; observed_at: string | null; query: string; status: string
  source: string | null; formula_version: string | null; symbols: string[]; by_symbol: Record<string, ReadingItem>
}

export function quoteCurrency(symbol: string, explicit?: string, item?: ReadingItem): string {
  if (item) return item.currency || ''
  const code = symbol.toUpperCase()
  const inferred = /^\d{6}(\.(SH|SZ|SS|BJ))?$/.test(code) ? 'CNY'
    : /^(\d{5}|\d{1,5}\.HK)$/.test(code) ? 'HKD'
      : /^[A-Z]{1,5}([.-][A-Z])?$/.test(code) ? 'USD' : ''
  const provided = typeof explicit === 'string' ? explicit.toUpperCase() : ''
  return provided && inferred && provided !== inferred ? '' : provided || inferred
}

export function quotePrice(value: number | null | undefined, currency: string | null) {
  if (value == null || !Number.isFinite(value)) return '暂无'
  if (!currency) return value.toFixed(2) + '（币种未确认）'
  return ['CNY', 'HKD', 'USD'].includes(currency) ? formatCurrency(value, currency) : currency + ' ' + value.toFixed(2)
}

export function retryHref(symbols?: string[] | null, query?: string | null) {
  return '/research?' + new URLSearchParams({ symbols: symbols?.join(',') || '', q: query || '' })
}

export function missingFromPartial(view: Reading | undefined, symbol: string) {
  return view?.status === 'partial' && !view.by_symbol[symbol]?.available
}
