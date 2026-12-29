'use client'

import { useState, useEffect } from 'react'
import { Button } from '@/components/ui/button'
import { ElapsedNote } from '@/components/ui/elapsed-note'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { DatePicker } from '@/components/ui/date-picker'
import { recentRange } from '@/lib/date-range'
import { DateRangePresets } from './DateRangePresets'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Loader2, Play } from 'lucide-react'
import {
  API,
  type StrategiesResponse,
  type WalkForwardAggregate,
  type WalkForwardRequest,
  type WalkForwardResponse,
} from '@/lib/utils'
import { backtestStrategyLabel } from '@/lib/strategy-label'
import { backtestErrorZh } from '@/lib/api-error'
import { formatParamsZh } from '@/lib/param-names'
import { formatSignedPercent, marketCashUnitZh } from '@/lib/format'
import { parseNumberList, requireDateField, requireDateOrder, requireIntField, requireNonEmptyText, requireNumberField } from '@/lib/parse'
import { deflatedSharpeVerdict } from '@/lib/verdicts'
import { ScrollRegion } from '@/components/ui/scroll-region'
import { metricLabelZh } from '@/lib/metric-label-zh'

// buy_and_hold has no tunable parameters: a single-configuration "search"
// carries no selection pressure, so the DSR (and this panel) excludes it.
const TUNABLE_STRATEGIES = new Set(['sma_crossover', 'rsi_strategy', 'macd_strategy', 'technical_score'])

export function WalkForwardForm({ defaultSymbol }: { defaultSymbol?: string } = {}) {
  const [strategies, setStrategies] = useState<StrategiesResponse | null>(null)
  const [symbol, setSymbol] = useState(defaultSymbol ?? '')
  const [strategy, setStrategy] = useState('sma_crossover')
  const [market, setMarket] = useState<'us' | 'cn'>('us')
  const [selectionMetric, setSelectionMetric] = useState<'sharpe' | 'cagr'>('sharpe')
  // The form opens on the last 3 years ending today, so a run on the defaults reads the latest bars.
  const [range] = useState(() => recentRange(3))
  const [startDate, setStartDate] = useState(range.start)
  const [endDate, setEndDate] = useState(range.end)
  const [initialCash, setInitialCash] = useState('10000')
  const [trainBars, setTrainBars] = useState('150')
  const [testBars, setTestBars] = useState('75')
  const [smaShort, setSmaShort] = useState('5, 10, 20')
  const [smaLong, setSmaLong] = useState('40, 60')
  const [rsiPeriod, setRsiPeriod] = useState('7, 14')
  const [rsiOverbought, setRsiOverbought] = useState('65, 70')
  const [rsiOversold, setRsiOversold] = useState('30, 35')
  const [fastPeriod, setFastPeriod] = useState('8, 12')
  const [slowPeriod, setSlowPeriod] = useState('21, 26')
  const [signalPeriod, setSignalPeriod] = useState('7, 9')
  const [scoreThreshold, setScoreThreshold] = useState('0, 10, 20, 30')
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState<WalkForwardResponse | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    API.getStrategies().then(setStrategies).catch(console.error)
  }, [])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    setError(null)
    setResult(null)

    try {
      const rawGrid: Record<string, string> =
        strategy === 'sma_crossover'
          ? { sma_short: smaShort, sma_long: smaLong }
          : strategy === 'rsi_strategy'
            ? { rsi_period: rsiPeriod, rsi_overbought: rsiOverbought, rsi_oversold: rsiOversold }
            : strategy === 'technical_score'
              ? { score_threshold: scoreThreshold }
              : { fast_period: fastPeriod, slow_period: slowPeriod, signal_period: signalPeriod }

      const param_grid: Record<string, number[]> = {}
      for (const [name, raw] of Object.entries(rawGrid)) {
        const values = parseNumberList(raw)
        if (values === null) {
          throw new Error(`参数 ${name} 的候选列表无效——请输入逗号分隔的数字（如 5, 10, 20）`)
        }
        param_grid[name] = values
      }

      const start = requireDateField('开始日期', startDate)
      const end = requireDateField('结束日期', endDate)
      requireDateOrder(start, end)
      const request: WalkForwardRequest = {
        symbol: requireNonEmptyText('股票代码', symbol).toUpperCase(),
        strategy: strategy as WalkForwardRequest['strategy'],
        start_date: start,
        end_date: end,
        param_grid,
        train_bars: requireIntField('train_bars', trainBars),
        test_bars: requireIntField('test_bars', testBars),
        initial_cash: requireNumberField('initial_cash', initialCash),
        market,
        selection_metric: selectionMetric,
      }

      setResult(await API.runWalkForward(request))
    } catch (err) {
      setError(err instanceof Error ? backtestErrorZh(err.message) : '选参失败')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Play className="h-5 w-5" />
            滚动选参
          </CardTitle>
          <CardDescription>
            滚动训练/测试窗口 · 训练段选参、测试段验证 · 结果含参数稳定性与折减夏普比率
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label htmlFor="wf-symbol">股票代码</Label>
                <Input
                  id="wf-symbol"
                  value={symbol}
                  onChange={(e) => setSymbol(e.target.value.toUpperCase())}
                  disabled={loading}
                  placeholder="如 AAPL 或 600519"
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="wf-strategy">策略</Label>
                <Select value={strategy} onValueChange={setStrategy} disabled={loading}>
                  <SelectTrigger id="wf-strategy">
                    <SelectValue placeholder="选择策略" />
                  </SelectTrigger>
                  <SelectContent>
                    {strategies?.strategies
                      .filter((s) => TUNABLE_STRATEGIES.has(s.name))
                      .map((s) => (
                        <SelectItem key={s.name} value={s.name}>
                          {backtestStrategyLabel(s)}
                        </SelectItem>
                      ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-2">
                <Label htmlFor="wf-market">市场</Label>
                <Select
                  value={market}
                  onValueChange={(v) => setMarket(v as 'us' | 'cn')}
                  disabled={loading}
                >
                  <SelectTrigger id="wf-market">
                    <SelectValue placeholder="选择市场" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="us">美股 (US)</SelectItem>
                    <SelectItem value="cn">A 股 (CN)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-2">
                <Label htmlFor="wf-metric">选参指标（训练段）</Label>
                <Select
                  value={selectionMetric}
                  onValueChange={(v) => setSelectionMetric(v as 'sharpe' | 'cagr')}
                  disabled={loading}
                >
                  <SelectTrigger id="wf-metric">
                    <SelectValue placeholder="选择指标" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="sharpe">{metricLabelZh('Sharpe')}</SelectItem>
                    <SelectItem value="cagr">{metricLabelZh('CAGR')}</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="flex items-end md:col-span-2">
                <DateRangePresets disabled={loading} onPick={(start, end) => { setStartDate(start); setEndDate(end) }} />
              </div>

              <div className="space-y-2">
                <Label>开始日期</Label>
                <DatePicker aria-label="开始日期" value={startDate} onChange={setStartDate} required yearsBefore={15} yearsAfter={0} disabled={loading} />
              </div>

              <div className="space-y-2">
                <Label>结束日期</Label>
                <DatePicker aria-label="结束日期" value={endDate} onChange={setEndDate} required yearsBefore={15} yearsAfter={0} disabled={loading} />
              </div>

              <div className="space-y-2">
                <Label htmlFor="wf-train">训练窗口（根）</Label>
                <Input
                  id="wf-train"
                  type="number"
                  value={trainBars}
                  onChange={(e) => setTrainBars(e.target.value)}
                  disabled={loading}
                  min="50"
                  step="25"
                />
                <p className="text-xs text-muted-foreground">每折用多少根 K 线挑参数，至少 50。</p>
              </div>

              <div className="space-y-2">
                <Label htmlFor="wf-test">测试窗口（根）</Label>
                <Input
                  id="wf-test"
                  type="number"
                  value={testBars}
                  onChange={(e) => setTestBars(e.target.value)}
                  disabled={loading}
                  min="10"
                  step="5"
                />
                <p className="text-xs text-muted-foreground">
                  挑好的参数随后在多少根 K 线上验证，至少 10；日期区间至少要容得下一个训练窗口加一个测试窗口。
                </p>
              </div>

              <div className="space-y-2">
                <Label htmlFor="wf-cash">初始资金（{marketCashUnitZh(market)}）</Label>
                <Input
                  id="wf-cash"
                  type="number"
                  value={initialCash}
                  onChange={(e) => setInitialCash(e.target.value)}
                  disabled={loading}
                  min="1000"
                  step="1000"
                />
              </div>

              {strategy === 'sma_crossover' && (
                <>
                  <div className="space-y-2">
                    <Label htmlFor="wf-sma-short">短周期候选</Label>
                    <Input
                      id="wf-sma-short"
                      aria-describedby="wf-sma-short-hint"
                      value={smaShort}
                      onChange={(e) => setSmaShort(e.target.value)}
                      disabled={loading}
                      placeholder="5, 10, 20"
                    />
                    <p id="wf-sma-short-hint" className="text-xs text-muted-foreground">逗号分隔；每个数是 K 线根数</p>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="wf-sma-long">长周期候选</Label>
                    <Input
                      id="wf-sma-long"
                      aria-describedby="wf-sma-long-hint"
                      value={smaLong}
                      onChange={(e) => setSmaLong(e.target.value)}
                      disabled={loading}
                      placeholder="40, 60"
                    />
                    <p id="wf-sma-long-hint" className="text-xs text-muted-foreground">逗号分隔；每个数是 K 线根数</p>
                  </div>
                </>
              )}

              {strategy === 'rsi_strategy' && (
                <>
                  <div className="space-y-2">
                    <Label htmlFor="wf-rsi-period">RSI 周期候选</Label>
                    <Input
                      id="wf-rsi-period"
                      aria-describedby="wf-rsi-period-hint"
                      value={rsiPeriod}
                      onChange={(e) => setRsiPeriod(e.target.value)}
                      disabled={loading}
                      placeholder="7, 14"
                    />
                    <p id="wf-rsi-period-hint" className="text-xs text-muted-foreground">逗号分隔；每个数是 K 线根数</p>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="wf-rsi-ob">超买阈值候选</Label>
                    <Input
                      id="wf-rsi-ob"
                      value={rsiOverbought}
                      onChange={(e) => setRsiOverbought(e.target.value)}
                      disabled={loading}
                      placeholder="65, 70"
                    />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="wf-rsi-os">超卖阈值候选</Label>
                    <Input
                      id="wf-rsi-os"
                      value={rsiOversold}
                      onChange={(e) => setRsiOversold(e.target.value)}
                      disabled={loading}
                      placeholder="30, 35"
                    />
                  </div>
                </>
              )}

              {strategy === 'macd_strategy' && (
                <>
                  <div className="space-y-2">
                    <Label htmlFor="wf-fast">快线 EMA 候选</Label>
                    <Input
                      id="wf-fast"
                      aria-describedby="wf-fast-hint"
                      value={fastPeriod}
                      onChange={(e) => setFastPeriod(e.target.value)}
                      disabled={loading}
                      placeholder="8, 12"
                    />
                    <p id="wf-fast-hint" className="text-xs text-muted-foreground">逗号分隔；每个数是 K 线根数</p>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="wf-slow">慢线 EMA 候选</Label>
                    <Input
                      id="wf-slow"
                      aria-describedby="wf-slow-hint"
                      value={slowPeriod}
                      onChange={(e) => setSlowPeriod(e.target.value)}
                      disabled={loading}
                      placeholder="21, 26"
                    />
                    <p id="wf-slow-hint" className="text-xs text-muted-foreground">逗号分隔；每个数是 K 线根数</p>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="wf-signal">信号线 EMA 候选</Label>
                    <Input
                      id="wf-signal"
                      aria-describedby="wf-signal-hint"
                      value={signalPeriod}
                      onChange={(e) => setSignalPeriod(e.target.value)}
                      disabled={loading}
                      placeholder="7, 9"
                    />
                    <p id="wf-signal-hint" className="text-xs text-muted-foreground">逗号分隔；每个数是 K 线根数</p>
                  </div>
                </>
              )}

              {strategy === 'technical_score' && (
                <div className="space-y-2">
                  <Label htmlFor="wf-score-threshold">信号分数阈值候选</Label>
                  <Input
                    id="wf-score-threshold"
                    value={scoreThreshold}
                    onChange={(e) => setScoreThreshold(e.target.value)}
                    disabled={loading}
                    placeholder="0, 10, 20, 30"
                  />
                  <p className="text-xs text-muted-foreground">
                    决策层技术面分的买入阈值（−100..100）；10 = 线上管线的 moderate_buy 档线
                  </p>
                </div>
              )}
            </div>

            {error && (
              <div className="text-sm text-destructive bg-destructive/10 p-3 rounded-md">
                {error}
              </div>
            )}

            <Button type="submit" disabled={loading} className="w-full">
              {loading ? (
                <>
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  正在选参...
                </>
              ) : (
                <>
                  <Play className="mr-2 h-4 w-4" />
                  开始选参
                </>
              )}
            </Button>
                    <ElapsedNote active={loading} />
        </form>
        </CardContent>
      </Card>

      {result && <WalkForwardResult result={result} />}
    </div>
  )
}

interface WalkForwardResultProps {
  result: WalkForwardResponse
}

function WalkForwardResult({ result }: WalkForwardResultProps) {
  const { aggregate, windows, configs_tested } = result
  // The backend counts every evaluation: each parameter combination on each window.
  const combos =
    windows.length > 0 && configs_tested % windows.length === 0
      ? configs_tested / windows.length
      : null

  if (aggregate.error) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>滚动选参结果</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="text-sm font-semibold text-amber-700 dark:text-amber-400">
            {backtestErrorZh(aggregate.error)}
          </div>
          <div className="text-xs text-muted-foreground mt-1">
            加长日期区间或缩短训练/测试窗口后重试
          </div>
        </CardContent>
      </Card>
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center justify-between">
          <span>滚动选参结果</span>
          <span className="text-sm font-normal text-muted-foreground">
            {combos === null
              ? `共 ${configs_tested} 次评估 · ${windows.length} 个窗口`
              : `比较 ${combos} 种参数组合 · ${windows.length} 个窗口 · 共 ${configs_tested} 次评估`}
          </span>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-6">
        <div className="grid grid-cols-2 md:grid-cols-6 gap-4">
          <div className="p-4 bg-muted/50 rounded-lg">
            <div className="text-sm text-muted-foreground">样本外平均每窗收益</div>
            <div
              className={`text-xl font-bold ${(aggregate.oos_return_mean ?? 0) >= 0 ? 'text-green-500' : 'text-red-500'}`}
            >
              {aggregate.oos_return_mean === null ? '—' : formatSignedPercent(aggregate.oos_return_mean)}
            </div>
          </div>
          <div className="p-4 bg-muted/50 rounded-lg">
            <div className="text-sm text-muted-foreground">样本外平均夏普比率</div>
            <div className="text-xl font-bold">
              {aggregate.oos_sharpe_mean === null ? '—' : aggregate.oos_sharpe_mean.toFixed(2)}
            </div>
          </div>
          <div className="p-4 bg-muted/50 rounded-lg">
            <div className="text-sm text-muted-foreground">亏损窗口</div>
            <div className="text-xl font-bold">
              {aggregate.losing_windows} / {aggregate.windows_run}
            </div>
          </div>
          <div className="p-4 bg-muted/50 rounded-lg">
            <div className="text-sm text-muted-foreground">参数稳定性</div>
            <div className="text-xl font-bold">
              {aggregate.param_stability === null
                ? '—'
                : `${(aggregate.param_stability * 100).toFixed(1)}%`}
            </div>
          </div>
          <div className="p-4 bg-muted/50 rounded-lg">
            <div className="text-sm text-muted-foreground">参数平台</div>
            <div className="text-xl font-bold">
              {aggregate.plateau_mean == null
                ? '—'
                : `${(aggregate.plateau_mean * 100).toFixed(1)}%`}
            </div>
            <div className="text-xs text-muted-foreground mt-1">
              选中的参数周围，相邻参数在训练段的成绩也靠前的占比
              {aggregate.plateau_band != null && `（前 ${(aggregate.plateau_band * 100).toFixed(0)}%）`}
            </div>
          </div>
          <div className="p-4 bg-muted/50 rounded-lg">
            <div className="text-sm text-muted-foreground">最差窗口</div>
            <div
              className={`text-xl font-bold ${aggregate.worst_window && aggregate.worst_window.test_return < 0 ? 'text-red-500' : 'text-green-500'}`}
            >
              {aggregate.worst_window === null ? '—' : formatSignedPercent(aggregate.worst_window.test_return)}
            </div>
          </div>
        </div>

        <DeflatedSharpeCard dsr={aggregate.deflated_sharpe} />

        <div className="space-y-2">
          <div className="text-sm font-medium">逐窗口明细</div>
          <ScrollRegion className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-left text-muted-foreground">
                  <th scope="col" className="py-2 pr-4 font-medium">测试窗口</th>
                  <th scope="col" className="py-2 pr-4 font-medium">选中参数</th>
                  <th scope="col" className="py-2 pr-4 font-medium">训练分</th>
                  <th scope="col" className="py-2 pr-4 font-medium">平台</th>
                  <th scope="col" className="py-2 pr-4 font-medium">样本外收益</th>
                </tr>
              </thead>
              <tbody>
                {windows.map((w) => (
                  <tr key={`${w.test_start}-${w.test_end}`} className="border-b">
                    <td className="py-2 pr-4 whitespace-nowrap">
                      {w.test_start.slice(0, 10)} ~ {w.test_end.slice(0, 10)}
                    </td>
                    <td className="py-2 pr-4 text-muted-foreground">{formatParamsZh(w.chosen_params)}</td>
                    <td className="py-2 pr-4">{w.train_score === null ? '—' : w.train_score.toFixed(2)}</td>
                    <td className="py-2 pr-4 text-muted-foreground">
                      {w.plateau_share == null ? '—' : `${Math.round(w.plateau_share * 100)}%`}
                    </td>
                    <td
                      className={`py-2 pr-4 font-medium ${w.test_return !== null && w.test_return < 0 ? 'text-red-500' : 'text-emerald-600 dark:text-emerald-400'}`}
                    >
                      {w.test_return === null ? '—' : formatSignedPercent(w.test_return)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollRegion>
        </div>
      </CardContent>
    </Card>
  )
}

function DeflatedSharpeCard({ dsr }: { dsr: WalkForwardAggregate['deflated_sharpe'] }) {
  if (!dsr) {
    return (
      <div className="space-y-2 pt-2 border-t">
        <div>
          <div className="text-sm font-medium">折减夏普比率（DSR）</div>
          <div className="text-xs text-muted-foreground">
            Bailey 与 López de Prado（2014）：试的配置越多，排在最前的成绩越可能只是运气；这里按试过的次数折减
          </div>
        </div>
        <div className="text-sm font-semibold text-amber-700 dark:text-amber-400">
          只试了一个配置、各配置成绩没有差异，或样本外区间太短，算不出折减夏普比率，这里不给读数。
        </div>
      </div>
    )
  }

  const verdict = deflatedSharpeVerdict(dsr.dsr)

  return (
    <div className="space-y-3 pt-2 border-t">
      <div>
        <div className="text-sm font-medium">折减夏普比率（DSR）</div>
        <div className="text-xs text-muted-foreground">
          Bailey 与 López de Prado（2014）：试的配置越多，排在最前的成绩越可能只是运气；这里按试过的次数折减
        </div>
      </div>
      <div className={`text-sm font-semibold ${verdict.cls}`}>{verdict.text}</div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="p-3 bg-muted/50 rounded-lg">
          <div className="text-xs text-muted-foreground">成绩高过运气的把握</div>
          <div className="text-lg font-bold">{(dsr.dsr * 100).toFixed(1)}%</div>
        </div>
        <div className="p-3 bg-muted/50 rounded-lg">
          <div className="text-xs text-muted-foreground">样本外夏普比率（年化）</div>
          <div className="text-lg font-bold">{dsr.sharpe_annualized.toFixed(2)}</div>
        </div>
        <div className="p-3 bg-muted/50 rounded-lg">
          <div className="text-xs text-muted-foreground">运气能到的夏普比率（年化）</div>
          <div className="text-lg font-bold">{dsr.sr0_annualized.toFixed(2)}</div>
        </div>
        <div className="p-3 bg-muted/50 rounded-lg">
          <div className="text-xs text-muted-foreground">参与比较的参数组合</div>
          <div className="text-lg font-bold">{dsr.n_trials} 种</div>
        </div>
      </div>
      <div className="text-xs text-muted-foreground">
        运气能到的夏普比率，是按参与比较的组合数估的：组合越多，纯运气里排最前的一个也越高。
      </div>
      {/* The two readings that need a definition sit closed until asked for, as the trade stats do. */}
      <div className="text-xs text-muted-foreground">
        各组合夏普比率的差距 ±{dsr.trial_sharpe_std_annualized.toFixed(2)} · 样本外 {dsr.oos_bars} 根
      </div>
      <details className="rounded-lg border border-border px-3 py-2 text-xs text-muted-foreground">
        <summary className="cursor-pointer font-medium text-foreground">指标说明 · 4 项</summary>
        <dl className="mt-2 space-y-1.5">
          {[
            ['各组合夏普比率的差距', '各组合的夏普比率离它们的平均水平有多远：越大，组合之间成绩越参差。'],
            [`样本外 ${dsr.oos_bars} 根`, '所有窗口的测试段加起来，一共多少个交易日。'],
            [`偏度 ${dsr.skew.toFixed(2)}`, '收益偏向哪一边：负得越多，大亏的窗口比大涨的窗口越多。'],
            [`峰度 ${dsr.kurtosis.toFixed(2)}`, '极端窗口有多少：0 是常态的基准，越大极端窗口越多。'],
          ].map(([term, meaning]) => (
            <div key={term} className="grid gap-1 sm:grid-cols-[14rem_1fr] sm:gap-3">
              <dt className="font-medium text-foreground">{term}</dt>
              <dd>{meaning}</dd>
            </div>
          ))}
        </dl>
      </details>
    </div>
  )
}

