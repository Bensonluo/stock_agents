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
import { sampleWarningZh } from '@/lib/sample-warning'
import { PeriodExtremesTable } from './PeriodExtremesTable'
import { WinPeriodsTable } from './WinPeriodsTable'
import { ScrollRegion } from '@/components/ui/scroll-region'

const BENCHMARK_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: '', label: '自动(账户默认)' },
  { value: '^GSPC', label: '标普 500(^GSPC)' },
  { value: '000001.SS', label: '上证综指(000001.SS)' },
  { value: '^HSI', label: '恒生指数(^HSI)' },
]

const TOP_SYMBOLS_CAP = 20

// How the benchmark of a performance reading was chosen, and a position's status.
const BENCHMARK_SOURCE_ZH: Record<string, string> = {
  override: '手动指定',
  mandate_universe: '委托的股票池',
  market_default: '市场默认',
}
const STATUS_ZH: Record<string, string> = {
  open: '持仓中',
  closed: '已平仓',
}

function signedClass(val: number | null | undefined): string {
  if (typeof val !== 'number' || !Number.isFinite(val)) return 'text-foreground'
  return val >= 0 ? 'text-green-700' : 'text-red-600'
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
      {sub && <div className="mt-0.5 text-xs text-muted-foreground font-mono">{sub}</div>}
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
          err instanceof Error ? err.message : '账户绩效归因加载失败'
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
              实盘表现与基准归因
            </CardTitle>
            <CardDescription>
              已实现与未实现盈亏的对账、交易摩擦，以及相对基准的风险指标，读自已保存的账本历史。
            </CardDescription>
          </div>
          <div className="flex items-center gap-2">
            <select
              aria-label="对比基准"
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
              刷新绩效
            </Button>
          </div>
        </div>
        {bm && (
          <div className="flex flex-wrap items-center gap-2 pt-1 text-xs text-muted-foreground">
            <Badge variant="outline" className="font-mono">
              基准：{bm.benchmark_ticker ?? '无'}
            </Badge>
            <span>来源：{BENCHMARK_SOURCE_ZH[bm.benchmark_source] ?? bm.benchmark_source}</span>
            {bm.status === 'ok' && (
              <span>
                · {bm.overlap_observations} 个配对区间(每年 {bm.periods_per_year} 期)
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
            正在加载绩效归因…
          </p>
        )}

        {history && !history.complete && (
          <div
            role="status"
            className="rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-foreground"
          >
            账本分析每张表最多读取最新的 {history.rows_limit?.toLocaleString('en-US')} 行；
            {history.truncated_tables.join('、')} 已达到上限，更早的行可能没有计入这些合计。
          </div>
        )}

        {bm?.benchmark_unavailable && (
          <div
            role="status"
            className="rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-foreground"
          >
            {bm.benchmark_ticker} 的基准行情当前不可用；组合指标、盈亏对账与个股归因仍按本地账本数据计算。
          </div>
        )}

        {!bm?.benchmark_unavailable && pm && pm.observations < 2 && (
          <div
            role="status"
            className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground"
          >
            至少需要 2 个净值记录(通过调仓或每日估值)才能计算时间序列风险比率和相对基准的图表。
          </div>
        )}

        {bm?.sample_warning && (
          <div className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
            {sampleWarningZh(bm)}
          </div>
        )}

        {pm && bm && bridge && costs && activity && symAttr && (
          <>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <KpiTile
                label="累计收益"
                value={fmtSignedPct(pm.total_return)}
                sub={`年化 ${fmtPct(pm.cagr)}`}
                toneClass={signedClass(pm.total_return)}
              />
              <KpiTile
                label="主动收益"
                value={fmtSignedPct(bm.cumulative_active_return)}
                sub={`基准 ${fmtPct(bm.benchmark_period_return)}`}
                toneClass={signedClass(bm.cumulative_active_return)}
              />
              <KpiTile
                label="信息比率"
                value={fmtNum(bm.information_ratio, 2)}
                sub={`跟踪误差 ${fmtPct(bm.tracking_error)}`}
              />
              <KpiTile
                label="夏普比率 / 最大回撤"
                value={fmtNum(pm.sharpe, 2)}
                sub={`回撤 ${fmtPct(pm.max_drawdown)} · 基准 ${fmtPct(bm.benchmark_max_drawdown)}`}
              />
              <KpiTile
                label="相对基准的 Beta"
                value={fmtNum(bm.beta, 2)}
                sub={`超额年化 ${fmtSignedPct(bm.alpha_annualized)} · R² ${fmtNum(bm.r_squared, 2)}`}
              />
              <KpiTile
                label="上涨捕获"
                value={fmtCapture(bm.upside_capture)}
                sub={`捕获比率 ${fmtNum(bm.capture_ratio, 2)}x`}
              />
              <KpiTile
                label="下跌捕获"
                value={fmtCapture(bm.downside_capture)}
                sub={`打击率 ${fmtPct(bm.batting_average, 1)}`}
              />
              <KpiTile
                label="交易摩擦"
                value={`${fmtNum(costs.friction_bps_of_initial_equity, 1)} bps`}
                sub={`平均每侧 ${fmtNum(costs.avg_friction_bps_per_side, 1)} bps`}
              />
            </div>

            {curve.length >= 2 && (
              <div className="space-y-4">
                <EquityBenchmarkChart
                  data={curve}
                  title={`模拟盘净值与${bm.benchmark_ticker ?? '基准'}`}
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

            <OmegaCurveChart metrics={pm} title="Omega 曲线 · 账户曲线" />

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
                  盈亏对账({currency})
                </h4>
                <span className="text-xs text-muted-foreground font-mono">
                  调仓 {activity.rebalance_count} 次 · 成交 {activity.fills_count} 笔 ·
                  换手 {fmtPct(activity.total_turnover, 1)}
                  {activity.orders_rejected > 0 ? ` · 拒单 ${activity.orders_rejected} 笔` : ''}
                </span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-xs">
                {[
                  { label: '初始资金', value: fmtMoney(bridge.initial_cash), cls: 'text-foreground' },
                  {
                    label: '已实现交易盈亏',
                    value: fmtSignedMoney(bridge.realized_trading_pnl),
                    cls: signedClass(bridge.realized_trading_pnl),
                  },
                  {
                    label: '未实现持仓盈亏',
                    value: fmtSignedMoney(bridge.unrealized_pnl),
                    cls: signedClass(bridge.unrealized_pnl),
                  },
                  {
                    label: '分红与公司行为',
                    value: fmtSignedMoney(corpActionsPnl),
                    cls: signedClass(corpActionsPnl),
                  },
                  {
                    label: '净盈亏合计',
                    value: fmtSignedMoney(bridge.total_pnl),
                    cls: signedClass(bridge.total_pnl),
                  },
                ].map((cell) => (
                  <div key={cell.label} className="rounded-md border border-border px-2.5 py-2">
                    <div className="text-xs text-muted-foreground">{cell.label}</div>
                    <div className={`mt-0.5 font-semibold font-mono ${cell.cls}`}>{cell.value}</div>
                  </div>
                ))}
              </div>
              <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground font-mono">
                <span>内含摩擦： {fmtMoney(costs.total_friction)}</span>
                <span>佣金与税费： {fmtMoney(costs.total_commission_and_tax)}</span>
                <span>滑点： {fmtMoney(costs.total_slippage_cost)}</span>
                <span>冲击成本： {fmtMoney(costs.total_impact_cost)}</span>
                <span>成交金额： {fmtMoney(costs.total_traded_notional)}</span>
              </div>
            </div>

            {symAttr.items.length > 0 && (
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                    个股盈亏归因(共 {symAttr.total_symbols} 只，列出 {symAttr.items.length} 只
                    {symAttr.omitted_symbols > 0 ? `，另有 ${symAttr.omitted_symbols} 只未列出` : ''})
                  </h4>
                  <span className="text-xs text-muted-foreground">按净盈亏的绝对值排序</span>
                </div>
                <ScrollRegion className="overflow-x-auto rounded-lg border border-border">
                  <table className="w-full text-xs">
                    <thead className="bg-muted/50">
                      <tr>
                        <th scope="col" className="px-3 py-2 text-left font-medium">代码</th>
                        <th scope="col" className="px-2.5 py-2 text-left font-medium">状态</th>
                        <th scope="col" className="px-2.5 py-2 text-right font-medium">权重</th>
                        <th scope="col" className="px-2.5 py-2 text-right font-medium">已实现</th>
                        <th scope="col" className="px-2.5 py-2 text-right font-medium">未实现</th>
                        <th scope="col" className="px-2.5 py-2 text-right font-medium">分红</th>
                        <th scope="col" className="px-2.5 py-2 text-right font-medium">摩擦</th>
                        <th scope="col" className="px-2.5 py-2 text-right font-medium">净盈亏</th>
                        <th scope="col" className="px-2.5 py-2 text-right font-medium">贡献</th>
                      </tr>
                    </thead>
                    <tbody>
                      {symAttr.items.map((row) => (
                        <tr key={row.symbol} className="border-t border-border">
                          <td className="px-3 py-2 font-medium font-mono">{row.symbol}</td>
                          <td className="px-2.5 py-2">
                            <Badge variant={row.status === 'open' ? 'secondary' : 'outline'}>
                              {STATUS_ZH[row.status] ?? row.status}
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
                </ScrollRegion>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
}
