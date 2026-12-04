import type { QuantDataMeta } from '@/lib/quant-api'

interface FundamentalsMetaBannerProps {
  dataMeta: QuantDataMeta
}

/** Displays CN PIT fundamental coverage, lag disclosure, and restatement caveat when loaded. */
export function FundamentalsMetaBanner({ dataMeta }: FundamentalsMetaBannerProps) {
  const funds = dataMeta.fundamentals
  if (!funds?.enabled) return null

  const total = dataMeta.loaded_symbols.length
  const filings = funds.loaded_symbols.length
  const marketCaps = funds.market_caps_symbols.length

  return (
    <div
      role="status"
      className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
    >
      <div className="font-medium text-foreground">
        CN Point-in-Time Fundamentals · PIT lag: notice_date + {funds.pit_lag_days}d · Filings:{' '}
        {filings}/{total} · Market caps: {marketCaps}/{total}
      </div>
      {filings === 0 && (
        <div>
          No CN fundamental filings matched the active universe; fundamental-only sleeves stay in
          cash rather than falling back to price signals.
        </div>
      )}
      <div>{funds.restatement_caveat}</div>
    </div>
  )
}
