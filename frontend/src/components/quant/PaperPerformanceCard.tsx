'use client'

import { useCallback, useEffect, useState } from 'react'
import { BarChart3, Loader2, RotateCcw } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { QUANT_API, type PaperPerformanceResponse } from '@/lib/quant-api'
import { fmtMoney, fmtNum, fmtPct } from './format'
import { DrawdownChart, EquityBenchmarkChart } from './QuantCharts'
import { OmegaCurveChart } from './OmegaCurveChart'
import { benchmarkWindowCards, rollingWindowsCards } from './rollingWindowsCards'
import { RollingBetaChart } from './RollingBetaChart'
import { RollingSharpeChart } from './RollingSharpeChart'
import { RollingVolatilityChart } from './RollingVolatilityChart'
import { MetricCardGroups } from './MetricCardGroups'
import { sharpeConfidenceCards, tailRatioCard, tailRiskCards } from './sharpeConfidence'
import { drawdownReadingCards } from './drawdownReadings'
import { monteCarloCards } from './monteCarloCards'
import { riskAdjustedCards } from './riskAdjusted'
import { PeriodExtremesTable } from './PeriodExtremesTable'
import { WinPeriodsTable } from './WinPeriodsTable'

const BENCHMARK_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: '', label: 'Auto (account default)' },
  { value: '^GSPC', label: 'S&P 500 (^GSPC)' },
  { value: '000001.SS', label: 'SSE Composite (000001.SS)' },
  { value: '^HSI', label: 'Hang Seng (^HSI)' },
]

const TOP_SYMBOLS_CAP = 20

function signedClass(val: number | null | undefined): string {
  if (typeof val !== 'number' || !Number.isFinite(val)) return 'text-foreground'
  return val >= 0 ? 'text-green-600' : 'text-red-600'
}

function fmtSignedMoney(val: number): string {
  return `${val >= 0 ? '+' : ''}${fmtMoney(val)}`
}

function fmtSignedPct(val: number | null | undefined, digits = 2): string {
  if (typeof val !== 'number' || !Number.isFinite(val)) return '—'
  return `${val >= 0 ? '+' : ''}${(val * 100).toFixed(digits)}%`
}

function fmtCapture(val: number | null | undefined): string {
  return typeof val === 'number' && Number.isFinite(val) ? `${(val * 100).toFixed(1)}%` : '—'
}

function KpiTile({
  label,
  value,
  sub,
  toneClass = 'text-foreground',
}: {
  label: string
  value: string
  sub?: string
  toneClass?: string
}) {
  return (
    <div className="rounded-md border border-border p-3">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className={`mt-1 text-base font-bold font-mono ${toneClass}`}>{value}</div>
      {sub && <div className="mt-0.5 text-[11px] text-muted-foreground font-mono">{sub}</div>}
    </div>
  )
}

export function PaperPerformanceCard({
  accountId,
  currency,
  refreshKey,
}: {
  accountId: string
  currency: string
  /** Changes whenever the parent's ledger snapshot changes, forcing an analytics refetch. */
  refreshKey: string
}) {
  const [benchmarkOverride, setBenchmarkOverride] = useState('')
  const [data, setData] = useState<PaperPerformanceResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const fetchPerformance = useCallback(
    async (benchmark: string) => {
      setLoading(true)
      setError(null)
      try {
        const res = await QUANT_API.getAccountPerformance(accountId, {
          benchmark: benchmark || undefined,
          top_symbols: TOP_SYMBOLS_CAP,
        })
        return res
      } catch (err: unknown) {
        const msg =
          err instanceof Error ? err.message : 'Failed to load account performance attribution'
        setError(msg)
        return null
      } finally {
        setLoading(false)
      }
    },
    [accountId]
  )

  useEffect(() => {
    let cancelled = false
    void fetchPerformance(benchmarkOverride).then((res) => {
      if (!cancelled && res) setData(res)
    })
    return () => {
      cancelled = true
    }
  }, [fetchPerformance, benchmarkOverride, refreshKey])

  const handleRefresh = () => {
    void fetchPerformance(benchmarkOverride).then((res) => {
      if (res) setData(res)
    })
  }

  const pm = data?.portfolio_metrics
  const bm = data?.benchmark_comparison
  const bridge = data?.pnl_bridge
  const costs = data?.cost_attribution
  const activity = data?.execution_activity
  const symAttr = data?.symbol_attribution
  const history = data?.ledger_history
  const curve = data?.equity_curve ?? []
  const corpActionsPnl = bridge ? bridge.dividend_income + bridge.split_cash_pnl : 0

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <BarChart3 className="h-4 w-4 text-primary" />
              Live Performance &amp; Benchmark Attribution
            </CardTitle>
            <CardDescription>
              Realized/unrealized P&amp;L reconciliation, implementation friction, and benchmark-relative
              risk metrics from persisted ledger history.
            </CardDescription>
          </div>
          <div className="flex items-center gap-2">
            <select
              aria-label="Comparison Benchmark"
              value={benchmarkOverride}
              onChange={(e) => setBenchmarkOverride(e.target.value)}
              disabled={loading}
              className="h-9 rounded-md border border-input bg-background px-2.5 text-xs"
            >
              {BENCHMARK_OPTIONS.map((opt) => (
                <option key={opt.value || 'auto'} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleRefresh}
              disabled={loading}
            >
              {loading ? (
                <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" />
              ) : (
                <RotateCcw className="h-3.5 w-3.5 mr-1" />
              )}
              Refresh Analytics
            </Button>
          </div>
        </div>
        {bm && (
          <div className="flex flex-wrap items-center gap-2 pt-1 text-xs text-muted-foreground">
            <Badge variant="outline" className="font-mono">
              Benchmark: {bm.benchmark_ticker ?? 'None'}
            </Badge>
            <span>Source: {bm.benchmark_source.replace('_', ' ')}</span>
            {bm.status === 'ok' && (
              <span>
                · {bm.overlap_observations} paired intervals ({bm.periods_per_year}/yr)
              </span>
            )}
          </div>
        )}
      </CardHeader>

      <CardContent className="space-y-5">
        {error && (
          <div
            role="alert"
            className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive"
          >
            {error}
          </div>
        )}

        {loading && !data && !error && (
          <p role="status" className="text-sm text-muted-foreground">
            Loading performance analytics…
          </p>
        )}

        {history && !history.complete && (
          <div
            role="status"
            className="rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-foreground"
          >
            Ledger analytics are capped at the {history.rows_limit?.toLocaleString('en-US')} newest
            rows per table; {history.truncated_tables.join(', ')} reached the cap, so older rows may
            be excluded from these totals.
          </div>
        )}

        {bm?.benchmark_unavailable && (
          <div
            role="status"
            className="rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-foreground"
          >
            Benchmark feed ({bm.benchmark_ticker}) is currently unavailable; portfolio metrics,
            P&amp;L reconciliation, and symbol attribution remain computed from local ledger data.
          </div>
        )}

        {!bm?.benchmark_unavailable && pm && pm.observations < 2 && (
          <div
            role="status"
            className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground"
          >
            Record at least 2 NAV sessions (via rebalance or daily mark-to-market) to compute
            time-series risk ratios and benchmark-relative charts.
          </div>
        )}

        {bm?.sample_warning && (
          <div className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
            {bm.sample_warning}
          </div>
        )}

        {pm && bm && bridge && costs && activity && symAttr && (
          <>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <KpiTile
                label="Total Return"
                value={fmtSignedPct(pm.total_return)}
                sub={`CAGR ${fmtPct(pm.cagr)}`}
                toneClass={signedClass(pm.total_return)}
              />
              <KpiTile
                label="Active Return"
                value={fmtSignedPct(bm.cumulative_active_return)}
                sub={`Benchmark ${fmtPct(bm.benchmark_period_return)}`}
                toneClass={signedClass(bm.cumulative_active_return)}
              />
              <KpiTile
                label="Information Ratio"
                value={fmtNum(bm.information_ratio, 2)}
                sub={`TE ${fmtPct(bm.tracking_error)}`}
              />
              <KpiTile
                label="Sharpe / Max DD"
                value={fmtNum(pm.sharpe, 2)}
                sub={`DD ${fmtPct(pm.max_drawdown)} · BM ${fmtPct(bm.benchmark_max_drawdown)}`}
              />
              <KpiTile
                label="Beta / Jensen Alpha"
                value={fmtNum(bm.beta, 2)}
                sub={`Alpha ${fmtSignedPct(bm.alpha_annualized)} · R² ${fmtNum(bm.r_squared, 2)}`}
              />
              <KpiTile
                label="Upside Capture"
                value={fmtCapture(bm.upside_capture)}
                sub={`Capture Ratio ${fmtNum(bm.capture_ratio, 2)}x`}
              />
              <KpiTile
                label="Downside Capture"
                value={fmtCapture(bm.downside_capture)}
                sub={`Batting Avg ${fmtPct(bm.batting_average, 1)}`}
              />
              <KpiTile
                label="Trading Friction"
                value={`${fmtNum(costs.friction_bps_of_initial_equity, 1)} bps`}
                sub={`Avg ${fmtNum(costs.avg_friction_bps_per_side, 1)} bps/side`}
              />
            </div>

            {curve.length >= 2 && (
              <div className="space-y-4">
                <EquityBenchmarkChart
                  data={curve}
                  title={`Paper Account NAV vs ${bm.benchmark_ticker ?? 'Benchmark'}`}
                />
                <DrawdownChart data={curve} />
                <RollingSharpeChart points={curve} />
                <RollingVolatilityChart points={curve} />
                <RollingBetaChart points={curve} title="账户曲线的滚动 beta"
                  subject="账户曲线的滚动 beta"
                />
              </div>
            )}

            {(pm.sharpe_band != null || pm.stability != null || pm.sharpe_above_zero_prob != null || pm.tail_ratio != null) && (
              <MetricCardGroups
                columns="grid-cols-2 lg:grid-cols-3"
                groups={[
                  {
                    title: '夏普比率的把握 · 账户曲线',
                    cards: [...sharpeConfidenceCards(pm), tailRatioCard(pm.tail_ratio), ...tailRiskCards(pm)],
                  },
                ]}
              />
            )}

            {pm.ulcer_index != null && (
              <MetricCardGroups
                columns="grid-cols-2 lg:grid-cols-3"
                groups={[
                  { title: '回撤读数 · 账户曲线', cards: drawdownReadingCards(pm) },
                ]}
              />
            )}

            {pm.risk_adjusted != null &&
              (() => {
                // A dash states no reading: a curve too short to read one shows fewer cards.
                const cards = riskAdjustedCards(pm.risk_adjusted).filter((card) => card.value !== '—')
                return cards.length > 0 ? (
                  <MetricCardGroups
                    columns="grid-cols-2 lg:grid-cols-3"
                    groups={[{ title: '风险调整读数 · 账户曲线', cards }]}
                  />
                ) : null
              })()}

            <OmegaCurveChart metrics={pm} title="Omega Curve · 账户曲线" />

            {pm.rolling_windows != null && (
              <MetricCardGroups
                columns="grid-cols-2 lg:grid-cols-3"
                groups={[{ title: '滚动窗口 · 账户曲线', cards: rollingWindowsCards(pm.rolling_windows) }]}
              />
            )}

            {benchmarkWindowCards(bm?.benchmark_rolling_windows).length > 0 && (
              <MetricCardGroups
                columns="grid-cols-2 lg:grid-cols-3"
                groups={[
                  { title: '滚动窗口 · 基准曲线', cards: benchmarkWindowCards(bm?.benchmark_rolling_windows) },
                ]}
              />
            )}

            {(pm.win_periods != null || pm.period_extremes != null) && (
              <div className="grid gap-4 lg:grid-cols-2">
                <WinPeriodsTable metrics={pm} />
                <PeriodExtremesTable metrics={pm} />
              </div>
            )}

            {pm.monte_carlo != null && (
              <MetricCardGroups
                columns="grid-cols-2 lg:grid-cols-3"
                groups={[
                  {
                    title: '打乱顺序模拟 · 账户曲线',
                    cards: monteCarloCards(pm.monte_carlo),
                  },
                ]}
              />
            )}

            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  P&amp;L Reconciliation Bridge ({currency})
                </h4>
                <span className="text-xs text-muted-foreground font-mono">
                  Rebalances: {activity.rebalance_count} · Fills: {activity.fills_count} ·
                  Turnover: {fmtPct(activity.total_turnover, 1)}
                  {activity.orders_rejected > 0 ? ` · Rejected: ${activity.orders_rejected}` : ''}
                </span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-xs">
                {[
                  { label: 'Initial Cash', value: fmtMoney(bridge.initial_cash), cls: 'text-foreground' },
                  {
                    label: 'Realized Trading',
                    value: fmtSignedMoney(bridge.realized_trading_pnl),
                    cls: signedClass(bridge.realized_trading_pnl),
                  },
                  {
                    label: 'Unrealized Open',
                    value: fmtSignedMoney(bridge.unrealized_pnl),
                    cls: signedClass(bridge.unrealized_pnl),
                  },
                  {
                    label: 'Dividends & Corp Act',
                    value: fmtSignedMoney(corpActionsPnl),
                    cls: signedClass(corpActionsPnl),
                  },
                  {
                    label: 'Total Net P&L',
                    value: fmtSignedMoney(bridge.total_pnl),
                    cls: signedClass(bridge.total_pnl),
                  },
                ].map((cell) => (
                  <div key={cell.label} className="rounded-md border border-border px-2.5 py-2">
                    <div className="text-[11px] text-muted-foreground">{cell.label}</div>
                    <div className={`mt-0.5 font-semibold font-mono ${cell.cls}`}>{cell.value}</div>
                  </div>
                ))}
              </div>
              <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted-foreground font-mono">
                <span>Embedded Friction: {fmtMoney(costs.total_friction)}</span>
                <span>Comm/Tax: {fmtMoney(costs.total_commission_and_tax)}</span>
                <span>Slippage: {fmtMoney(costs.total_slippage_cost)}</span>
                <span>Impact: {fmtMoney(costs.total_impact_cost)}</span>
                <span>Notional: {fmtMoney(costs.total_traded_notional)}</span>
              </div>
            </div>

            {symAttr.items.length > 0 && (
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                    Symbol P&amp;L Attribution (top {symAttr.items.length} of {symAttr.total_symbols}
                    {symAttr.omitted_symbols > 0 ? `, ${symAttr.omitted_symbols} omitted` : ''})
                  </h4>
                  <span className="text-[11px] text-muted-foreground">Ranked by |Net P&amp;L|</span>
                </div>
                <div className="overflow-x-auto rounded-lg border border-border">
                  <table className="w-full text-xs">
                    <thead className="bg-muted/50">
                      <tr>
                        <th className="px-3 py-2 text-left font-medium">Symbol</th>
                        <th className="px-2.5 py-2 text-left font-medium">Status</th>
                        <th className="px-2.5 py-2 text-right font-medium">Weight</th>
                        <th className="px-2.5 py-2 text-right font-medium">Realized</th>
                        <th className="px-2.5 py-2 text-right font-medium">Unrealized</th>
                        <th className="px-2.5 py-2 text-right font-medium">Dividends</th>
                        <th className="px-2.5 py-2 text-right font-medium">Friction</th>
                        <th className="px-2.5 py-2 text-right font-medium">Net P&amp;L</th>
                        <th className="px-2.5 py-2 text-right font-medium">Contrib</th>
                      </tr>
                    </thead>
                    <tbody>
                      {symAttr.items.map((row) => (
                        <tr key={row.symbol} className="border-t border-border">
                          <td className="px-3 py-2 font-medium font-mono">{row.symbol}</td>
                          <td className="px-2.5 py-2">
                            <Badge variant={row.status === 'open' ? 'secondary' : 'outline'}>
                              {row.status}
                            </Badge>
                          </td>
                          <td className="px-2.5 py-2 text-right font-mono">
                            {fmtPct(row.current_weight, 1)}
                          </td>
                          <td className={`px-2.5 py-2 text-right font-mono ${signedClass(row.realized_pnl)}`}>
                            {fmtSignedMoney(row.realized_pnl)}
                          </td>
                          <td className={`px-2.5 py-2 text-right font-mono ${signedClass(row.unrealized_pnl)}`}>
                            {fmtSignedMoney(row.unrealized_pnl)}
                          </td>
                          <td className="px-2.5 py-2 text-right font-mono">
                            {fmtMoney(row.dividend_income)}
                          </td>
                          <td className="px-2.5 py-2 text-right font-mono text-muted-foreground">
                            {fmtMoney(row.friction_paid)}
                          </td>
                          <td className={`px-2.5 py-2 text-right font-mono font-semibold ${signedClass(row.net_pnl)}`}>
                            {fmtSignedMoney(row.net_pnl)}
                          </td>
                          <td className={`px-2.5 py-2 text-right font-mono ${signedClass(row.return_contribution)}`}>
                            {fmtSignedPct(row.return_contribution, 2)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
}
