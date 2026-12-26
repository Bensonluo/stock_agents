'use client'

import { useState, useEffect } from 'react'
import { Button } from '@/components/ui/button'
import { ElapsedNote } from '@/components/ui/elapsed-note'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { DatePicker } from '@/components/ui/date-picker'
import { DateRangePresets } from './DateRangePresets'
import { recentRange } from '@/lib/date-range'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Loader2, Play } from 'lucide-react'
import { backtestStrategyLabel } from '@/lib/strategy-label'
import { backtestErrorZh } from '@/lib/api-error'
import { API, type BacktestRequest, type BacktestResponse, type StrategiesResponse } from '@/lib/utils'
import { cashUnitZh, formatSignedPercent, moneySymbol } from '@/lib/format'
import {
  requireDateField,
  requireDateOrder,
  requireIntField,
  requireLessThan,
  requireNonEmptyText,
  requireNumberField,
} from '@/lib/parse'
import { nullBenchmarkVerdict } from '@/lib/verdicts'
import { BacktestChart } from './BacktestChart'
import { TradeListTable } from './TradeListTable'
import { TradeStatsTable } from './TradeStatsTable'
import { BenchmarkSection } from './BenchmarkSection'
import { MonteCarloSection } from './MonteCarloSection'
import { DistributionSection } from './DistributionSection'
import { DrawdownReadingsSection } from './DrawdownReadingsSection'
import { RiskAdjustedReadingsSection } from './RiskAdjustedReadingsSection'
import { PeriodExtremesTable } from '../quant/PeriodExtremesTable'
import { WinPeriodsTable } from '../quant/WinPeriodsTable'
import { SharpeConfidenceSection } from './SharpeConfidenceSection'
import { benchmarkSymbolOf } from '@/lib/benchmark-reading'
import { mergeBenchmarkCurve } from '@/lib/backtest-benchmark-curve'
import { DrawdownEpisodesTable } from '@/components/quant/DrawdownEpisodesTable'
import { MetricCardGroups } from '@/components/quant/MetricCardGroups'
import { OmegaCurveChart } from '@/components/quant/OmegaCurveChart'
import {
  benchmarkWindowCards,
  rollingWindowsCards,
} from '@/components/quant/rollingWindowsCards'
import { RollingBetaChart } from '@/components/quant/RollingBetaChart'
import { RollingSharpeChart } from '@/components/quant/RollingSharpeChart'
import { RollingVolatilityChart } from '@/components/quant/RollingVolatilityChart'

/** A run's bars as the rolling charts read them; the benchmark's mark rides on the bars it shares. */
function rollingPoints(result: { equity: Array<{ date: string; value: number }>; benchmark_equity?: unknown }) {
  return mergeBenchmarkCurve(result.equity, result.benchmark_equity).map((row) => ({
    date: row.date,
    equity: row.value,
    benchmark: row.benchmark,
  }))
}

// `defaultSymbol` is the code a link named; a form opened on its own starts with none picked, the
// way the research form does, since the reader brings the stock.
export function BacktestForm({ defaultSymbol }: { defaultSymbol?: string } = {}) {
  const [strategies, setStrategies] = useState<StrategiesResponse | null>(null)
  const [symbol, setSymbol] = useState(defaultSymbol ?? '')
  const [strategy, setStrategy] = useState('sma_crossover')
  // The form opens on the last year ending today, so a run on the defaults reads the latest bars.
  const [range] = useState(() => recentRange(1))
  const [startDate, setStartDate] = useState(range.start)
  const [endDate, setEndDate] = useState(range.end)
  const [initialCash, setInitialCash] = useState('10000')
  const [benchmarkSymbol, setBenchmarkSymbol] = useState('')
  const [smaShort, setSmaShort] = useState('20')
  const [smaLong, setSmaLong] = useState('50')
  const [rsiPeriod, setRsiPeriod] = useState('14')
  const [rsiOverbought, setRsiOverbought] = useState('70')
  const [rsiOversold, setRsiOversold] = useState('30')
  const [fastPeriod, setFastPeriod] = useState('12')
  const [slowPeriod, setSlowPeriod] = useState('26')
  const [signalPeriod, setSignalPeriod] = useState('9')
  const [scoreThreshold, setScoreThreshold] = useState('10')
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState<BacktestResponse | null>(null)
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
      const selectedStrategy = strategy as BacktestRequest['strategy']
      const start = requireDateField('开始日期', startDate)
      const end = requireDateField('结束日期', endDate)
      requireDateOrder(start, end)
      const request: BacktestRequest = {
        symbol: requireNonEmptyText('股票代码', symbol).toUpperCase(),
        strategy: selectedStrategy,
        start_date: start,
        end_date: end,
        initial_cash: requireNumberField('初始资金', initialCash),
      }
      const benchmark = benchmarkSymbol.trim()
      if (benchmark) request.benchmark_symbol = benchmark
      if (selectedStrategy === 'sma_crossover') {
        const short = requireIntField('sma_short', smaShort)
        const long = requireIntField('sma_long', smaLong)
        requireLessThan('sma_short', 'sma_long', short, long)
        request.sma_short = short
        request.sma_long = long
      } else if (selectedStrategy === 'rsi_strategy') {
        request.rsi_period = requireIntField('rsi_period', rsiPeriod)
        const overbought = requireNumberField('rsi_overbought', rsiOverbought)
        const oversold = requireNumberField('rsi_oversold', rsiOversold)
        requireLessThan('rsi_oversold', 'rsi_overbought', oversold, overbought)
        request.rsi_overbought = overbought
        request.rsi_oversold = oversold
      } else if (selectedStrategy === 'macd_strategy') {
        const fast = requireIntField('fast_period', fastPeriod)
        const slow = requireIntField('slow_period', slowPeriod)
        requireLessThan('fast_period', 'slow_period', fast, slow)
        request.fast_period = fast
        request.slow_period = slow
        request.signal_period = requireIntField('signal_period', signalPeriod)
      } else if (selectedStrategy === 'technical_score') {
        request.score_threshold = requireNumberField('score_threshold', scoreThreshold)
      }

      const response = await API.runBacktest(request)
      setResult(response)
    } catch (err) {
      setError(err instanceof Error ? backtestErrorZh(err.message) : '回测失败')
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
            运行回测
          </CardTitle>
          <CardDescription>
            下一根 K 线成交 · 含交易成本 · 基准对比与完整指标
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label htmlFor="symbol">股票代码</Label>
                <Input
                  id="symbol"
                  value={symbol}
                  onChange={(e) => setSymbol(e.target.value.toUpperCase())}
                  disabled={loading}
                  placeholder="如 AAPL 或 600519"
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="strategy">策略</Label>
                <Select value={strategy} onValueChange={setStrategy} disabled={loading}>
                  <SelectTrigger id="strategy">
                    <SelectValue placeholder="选择策略" />
                  </SelectTrigger>
                  <SelectContent>
                    {strategies?.strategies.map((s) => (
                      <SelectItem key={s.name} value={s.name}>
                        {backtestStrategyLabel(s)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="flex items-end md:col-span-2">
                <DateRangePresets disabled={loading} onPick={(start, end) => { setStartDate(start); setEndDate(end) }} />
              </div>

              <div className="space-y-2">
                <Label>开始日期</Label>
                <DatePicker
                  aria-label="开始日期"
                  required
                  value={startDate}
                  onChange={setStartDate}
                  yearsBefore={15}
                  yearsAfter={0}
                  disabled={loading}
                />
              </div>

              <div className="space-y-2">
                <Label>结束日期</Label>
                <DatePicker
                  aria-label="结束日期"
                  value={endDate}
                  onChange={setEndDate}
                  required
                  yearsBefore={15}
                  yearsAfter={0}
                  disabled={loading}
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="initial_cash">初始资金（{cashUnitZh(symbol)}）</Label>
                <Input
                  id="initial_cash"
                  type="number"
                  value={initialCash}
                  onChange={(e) => setInitialCash(e.target.value)}
                  disabled={loading}
                  min="1000"
                  step="1000"
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="benchmark_symbol">基准代码（选填）</Label>
                <Input
                  id="benchmark_symbol"
                  value={benchmarkSymbol}
                  onChange={(e) => setBenchmarkSymbol(e.target.value)}
                  disabled={loading}
                  placeholder="例如 ^GSPC"
                />
              </div>

              {strategy === 'sma_crossover' && (
                <>
                  <div className="space-y-2">
                    <Label htmlFor="sma_short">短周期</Label>
                    <Input
                      id="sma_short"
                      type="number"
                      aria-describedby="sma_short-hint"
                      value={smaShort}
                      onChange={(e) => setSmaShort(e.target.value)}
                      disabled={loading}
                      min="5"
                      max="100"
                    />
<p id="sma_short-hint" className="text-xs text-muted-foreground">短均线用多少根 K 线平均（5–100）</p>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="sma_long">长周期</Label>
                    <Input
                      id="sma_long"
                      type="number"
                      aria-describedby="sma_long-hint"
                      value={smaLong}
                      onChange={(e) => setSmaLong(e.target.value)}
                      disabled={loading}
                      min="10"
                      max="200"
                    />
<p id="sma_long-hint" className="text-xs text-muted-foreground">长均线用多少根 K 线平均（10–200）</p>
                  </div>
                </>
              )}

              {strategy === 'rsi_strategy' && (
                <>
                  <div className="space-y-2">
                    <Label htmlFor="rsi_period">RSI 周期</Label>
                    <Input id="rsi_period" type="number" aria-describedby="rsi_period-hint" value={rsiPeriod} onChange={(e) => setRsiPeriod(e.target.value)} disabled={loading} min="5" max="50" />
<p id="rsi_period-hint" className="text-xs text-muted-foreground">RSI 用多少根 K 线计算（5–50）</p>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="rsi_overbought">超买阈值</Label>
                    <Input id="rsi_overbought" type="number" aria-describedby="rsi_overbought-hint" value={rsiOverbought} onChange={(e) => setRsiOverbought(e.target.value)} disabled={loading} min="50" max="100" />
<p id="rsi_overbought-hint" className="text-xs text-muted-foreground">RSI 高于此值视为超买（50–100）</p>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="rsi_oversold">超卖阈值</Label>
                    <Input id="rsi_oversold" type="number" aria-describedby="rsi_oversold-hint" value={rsiOversold} onChange={(e) => setRsiOversold(e.target.value)} disabled={loading} min="0" max="50" />
<p id="rsi_oversold-hint" className="text-xs text-muted-foreground">RSI 低于此值视为超卖（0–50）</p>
                  </div>
                </>
              )}

              {strategy === 'macd_strategy' && (
                <>
                  <div className="space-y-2">
                    <Label htmlFor="fast_period">快线 EMA</Label>
                    <Input id="fast_period" type="number" aria-describedby="fast_period-hint" value={fastPeriod} onChange={(e) => setFastPeriod(e.target.value)} disabled={loading} min="2" max="100" />
<p id="fast_period-hint" className="text-xs text-muted-foreground">快线用多少根 K 线平均（2–100）</p>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="slow_period">慢线 EMA</Label>
                    <Input id="slow_period" type="number" aria-describedby="slow_period-hint" value={slowPeriod} onChange={(e) => setSlowPeriod(e.target.value)} disabled={loading} min="3" max="200" />
<p id="slow_period-hint" className="text-xs text-muted-foreground">慢线用多少根 K 线平均（3–200）</p>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="signal_period">信号线 EMA</Label>
                    <Input id="signal_period" type="number" aria-describedby="signal_period-hint" value={signalPeriod} onChange={(e) => setSignalPeriod(e.target.value)} disabled={loading} min="2" max="100" />
<p id="signal_period-hint" className="text-xs text-muted-foreground">信号线用多少根 K 线平均（2–100）</p>
                  </div>
                </>
              )}

              {strategy === 'technical_score' && (
                <div className="space-y-2">
                  <Label htmlFor="score_threshold">信号分数阈值</Label>
                  <Input id="score_threshold" type="number" value={scoreThreshold} onChange={(e) => setScoreThreshold(e.target.value)} disabled={loading} min="-100" max="100" />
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
                  正在运行回测...
                </>
              ) : (
                <>
                  <Play className="mr-2 h-4 w-4" />
                  开始回测
                </>
              )}
            </Button>
                    <ElapsedNote active={loading} />
        </form>
        </CardContent>
      </Card>

      {result && <BacktestResult result={result} />}
    </div>
  )
}

interface BacktestResultProps {
  result: BacktestResponse
}

function BacktestResult({ result }: BacktestResultProps) {
  const isProfitable = result.total_return >= 0
  const money = moneySymbol(result.symbol)

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center justify-between">
            <span>回测结果</span>
            <span className={`text-sm font-normal ${isProfitable ? 'text-green-500' : 'text-red-500'}`}>
              {isProfitable ? '+' : ''}{result.total_return_pct.toFixed(2)}%
            </span>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-6">
          {/* Chart */}
          <BacktestChart
            data={result.equity}
            initialCash={result.initial_cash}
            benchmarkSymbol={benchmarkSymbolOf(result.benchmark)}
            benchmark={result.benchmark_equity}
            symbol={result.symbol}
          />

          {result.benchmark_equity && (
            <RollingBetaChart
              title={`相对 ${benchmarkSymbolOf(result.benchmark) ?? '基准'} 的滚动 beta`}
              points={mergeBenchmarkCurve(result.equity, result.benchmark_equity).map((row) => ({
                date: row.date,
                equity: row.value,
                benchmark: row.benchmark,
              }))}
            />
          )}

          <RollingSharpeChart points={rollingPoints(result)} title="滚动夏普比率" />
          <RollingVolatilityChart points={rollingPoints(result)} title="滚动波动率" />

          <DrawdownEpisodesTable episodes={result.drawdown_episodes} />

          {/* Stats Grid */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="p-4 bg-muted/50 rounded-lg">
              <div className="text-sm text-muted-foreground">初始资金</div>
              <div className="text-xl font-bold">{money}{result.initial_cash.toLocaleString()}</div>
            </div>
            <div className="p-4 bg-muted/50 rounded-lg">
              <div className="text-sm text-muted-foreground">期末总值</div>
              <div className={`text-xl font-bold ${isProfitable ? 'text-green-500' : 'text-red-500'}`}>
                {money}{result.final_value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </div>
            </div>
            <div className="p-4 bg-muted/50 rounded-lg">
              <div className="text-sm text-muted-foreground">总收益</div>
              <div className={`text-xl font-bold ${isProfitable ? 'text-green-500' : 'text-red-500'}`}>
                {isProfitable ? '+' : ''}{money}{result.total_return.toFixed(2)}
              </div>
            </div>
            <div className="p-4 bg-muted/50 rounded-lg">
              <div className="text-sm text-muted-foreground">年化收益</div>
              <div className={`text-xl font-bold ${result.annual_return >= 0 ? 'text-green-500' : 'text-red-500'}`}>
                {result.annual_return >= 0 ? '+' : ''}{result.annual_return.toFixed(2)}%
              </div>
            </div>
            <div className="p-4 bg-muted/50 rounded-lg">
              <div className="text-sm text-muted-foreground">夏普比率</div>
              <div className="text-xl font-bold">{result.sharpe_ratio.toFixed(2)}</div>
            </div>
            <div className="p-4 bg-muted/50 rounded-lg">
              <div className="text-sm text-muted-foreground">最大回撤</div>
              <div className="text-xl font-bold text-red-500">-{result.max_drawdown.toFixed(2)}%</div>
            </div>
            <div className="p-4 bg-muted/50 rounded-lg">
              <div className="text-sm text-muted-foreground">胜率</div>
              <div className="text-xl font-bold">{result.win_rate.toFixed(1)}%</div>
            </div>
            <div className="p-4 bg-muted/50 rounded-lg">
              <div className="text-sm text-muted-foreground">总交易次数</div>
              <div className="text-xl font-bold">{result.total_trades}</div>
            </div>
          </div>

          <MonteCarloSection reading={result.monte_carlo} />

          <DistributionSection distribution={result.distribution} />
          <SharpeConfidenceSection reading={result.sharpe_confidence} />
          <DrawdownReadingsSection reading={result.drawdown_readings} />
          <RiskAdjustedReadingsSection reading={result.risk_adjusted_readings} />
          <OmegaCurveChart metrics={result} />
          {result.rolling_windows != null && (
            <MetricCardGroups
              columns="grid-cols-2 lg:grid-cols-3"
              groups={[
                {
                  title: 'Rolling Window',
                  cards: [
                    ...rollingWindowsCards(result.rolling_windows),
                    ...benchmarkWindowCards(result.benchmark_rolling_windows),
                  ],
                },
              ]}
            />
          )}
          <div className="grid gap-4 lg:grid-cols-2">
            <WinPeriodsTable metrics={result} />
            <PeriodExtremesTable metrics={result} />
          </div>

          <BenchmarkSection benchmark={result.benchmark} />

          <TradeStatsTable stats={result.trade_stats} symbol={result.symbol} />

          <TradeListTable trades={result.trades} />

          {result.null_benchmark && <NullBenchmarkCard nb={result.null_benchmark} />}
        </CardContent>
      </Card>
    </div>
  )
}

function NullBenchmarkCard({ nb }: { nb: NonNullable<BacktestResponse['null_benchmark']> }) {
  const verdict = nullBenchmarkVerdict(nb.p_value)

  return (
    <div className="space-y-3 pt-2 border-t">
      <div>
        <div className="text-sm font-medium">信号 vs 噪音 · 随机入场基准</div>
        <div className="text-xs text-muted-foreground">
          Monte Carlo {nb.iterations} 次抽样：同样的 {nb.matched_round_trips} 段持仓时长、同一行情、同一成本，仅入场时点随机
        </div>
      </div>
      <div className={`text-sm font-semibold ${verdict.cls}`}>{verdict.text}</div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="p-3 bg-muted/50 rounded-lg">
          <div className="text-xs text-muted-foreground">策略收益</div>
          <div className="text-lg font-bold">{formatSignedPercent(nb.strategy_return)}</div>
        </div>
        <div className="p-3 bg-muted/50 rounded-lg">
          <div className="text-xs text-muted-foreground">随机入场中位数</div>
          <div className="text-lg font-bold">{formatSignedPercent(nb.null_return_p50)}</div>
        </div>
        <div className="p-3 bg-muted/50 rounded-lg">
          <div className="text-xs text-muted-foreground">随机区间（P5–P95）</div>
          {/* A phone's tile is narrower than the two readings: the line breaks between them, not inside one. */}
          <div className="flex flex-wrap gap-x-1.5 text-lg font-bold">
            <span className="whitespace-nowrap">{formatSignedPercent(nb.null_return_p05)}</span>
            <span className="whitespace-nowrap">~ {formatSignedPercent(nb.null_return_p95)}</span>
          </div>
        </div>
        <div className="p-3 bg-muted/50 rounded-lg">
          <div className="text-xs text-muted-foreground">百分位 / p 值</div>
          <div className="flex flex-wrap gap-x-1.5 text-lg font-bold">
            <span className="whitespace-nowrap">{(nb.percentile * 100).toFixed(0)} 分位</span>
            <span className="whitespace-nowrap">p={nb.p_value.toFixed(3)}</span>
          </div>
        </div>
      </div>
    </div>
  )
}
