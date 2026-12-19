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
      <div>
        A 股基本面覆盖：财报 {filings}/{total} 只，市值 {marketCaps}/{total} 只；财报按公告日后 {funds.pit_lag_days} 天可见。
      </div>
      {filings === 0 && (
        <div>
          没有加载到 A 股财报，纯基本面策略持有现金等待，不用价格信号替代。
          No CN fundamental filings matched the active universe; fundamental-only sleeves stay in
          cash rather than falling back to price signals.
        </div>
      )}
      {funds.restatement_caveat === 'Eastmoney financial indicators reflect latest-reported values per period; historical restatements between notice_date and update_date are not versioned.' && (
        <div>财报指标使用每期最新公布值；历史更正未保留逐次版本，可能影响过去时点的比较。</div>
      )}
      <div>{funds.restatement_caveat}</div>
    </div>
  )
}
