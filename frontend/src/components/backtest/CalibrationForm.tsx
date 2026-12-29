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
import { Loader2, Target } from 'lucide-react'
import {
  API,
  type CalibrateRequest,
  type CalibrateResponse,
  type CalibrationHorizon,
  type StrategiesResponse,
} from '@/lib/utils'
import { backtestStrategyLabel } from '@/lib/strategy-label'
import { backtestErrorZh } from '@/lib/api-error'
import { formatParamsZh } from '@/lib/param-names'
import { formatSignedPercent } from '@/lib/format'
import { parseNumberList, requireDateField, requireDateOrder, requireNonEmptyText, requireNumberField } from '@/lib/parse'
import { calibrationVerdict } from '@/lib/verdicts'
import { ScrollRegion } from '@/components/ui/scroll-region'

// Same filter as the walk-forward tab: buy-and-hold has no entry signal to
// calibrate (its single "entry" is bar zero — time itself, not a signal).
const TUNABLE_STRATEGIES = new Set(['sma_crossover', 'rsi_strategy', 'macd_strategy', 'technical_score'])

export function CalibrationForm({ defaultSymbol }: { defaultSymbol?: string } = {}) {
  const [strategies, setStrategies] = useState<StrategiesResponse | null>(null)
  const [symbol, setSymbol] = useState(defaultSymbol ?? '')
  const [strategy, setStrategy] = useState('sma_crossover')
  // The form opens on the last 3 years ending today, so a run on the defaults reads the latest bars.
  const [range] = useState(() => recentRange(3))
  const [startDate, setStartDate] = useState(range.start)
  const [endDate, setEndDate] = useState(range.end)
  const [horizons, setHorizons] = useState('20, 60')
  const [benchmark, setBenchmark] = useState('')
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
  const [result, setResult] = useState<CalibrateResponse | null>(null)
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
      const parsedHorizons = parseNumberList(horizons)
      if (parsedHorizons === null || parsedHorizons.some((v) => v < 1)) {
        throw new Error('持有视野列表无效——请输入逗号分隔的正整数（如 20, 60，单位为交易日）')
      }

      const rawParams: Record<string, string> =
        strategy === 'sma_crossover'
          ? { sma_short: smaShort, sma_long: smaLong }
          : strategy === 'rsi_strategy'
            ? { rsi_period: rsiPeriod, rsi_overbought: rsiOverbought, rsi_oversold: rsiOversold }
            : strategy === 'technical_score'
              ? { score_threshold: scoreThreshold }
              : { fast_period: fastPeriod, slow_period: slowPeriod, signal_period: signalPeriod }

      const strategy_params: Record<string, number> = {}
      for (const [name, raw] of Object.entries(rawParams)) {
        strategy_params[name] = requireNumberField(name, raw)
      }

      const trimmedBenchmark = benchmark.trim().toUpperCase()
      const start = requireDateField('开始日期', startDate)
      const end = requireDateField('结束日期', endDate)
      requireDateOrder(start, end)
      const request: CalibrateRequest = {
        symbol: requireNonEmptyText('股票代码', symbol).toUpperCase(),
        strategy: strategy as CalibrateRequest['strategy'],
        start_date: start,
        end_date: end,
        horizons: [...new Set(parsedHorizons)],
        strategy_params,
        ...(trimmedBenchmark ? { benchmark_symbol: trimmedBenchmark } : {}),
      }

      setResult(await API.calibrateSignals(request))
    } catch (err) {
      setError(err instanceof Error ? backtestErrorZh(err.message) : '校准失败')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Target className="h-5 w-5" />
            信号校准
          </CardTitle>
          <CardDescription>
            入场信号的事后命中率 · Wilson 保守下界按样本量折减 · 分年分解暴露失效年份
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label htmlFor="cal-symbol">股票代码</Label>
                <Input
                  id="cal-symbol"
                  value={symbol}
                  onChange={(e) => setSymbol(e.target.value.toUpperCase())}
                  disabled={loading}
                  placeholder="如 AAPL 或 600519"
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="cal-strategy">策略</Label>
                <Select value={strategy} onValueChange={setStrategy} disabled={loading}>
                  <SelectTrigger id="cal-strategy">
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
                <Label htmlFor="cal-horizons">持有视野（交易日，逗号或顿号分隔）</Label>
                <Input
                  id="cal-horizons"
                  value={horizons}
                  onChange={(e) => setHorizons(e.target.value)}
                  disabled={loading}
                  placeholder="20, 60"
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="cal-benchmark">基准（可选）</Label>
                <Input
                  id="cal-benchmark"
                  value={benchmark}
                  onChange={(e) => setBenchmark(e.target.value.toUpperCase())}
                  disabled={loading}
                  placeholder="如 SPY——命中=跑赢基准，留空=绝对收益为正"
                />
              </div>

              {strategy === 'sma_crossover' && (
                <>
                  <div className="space-y-2">
                    <Label htmlFor="cal-sma-short">短周期</Label>
                    <Input
                      id="cal-sma-short"
                      aria-describedby="cal-sma-short-hint"
                      type="number"
                      value={smaShort}
                      onChange={(e) => setSmaShort(e.target.value)}
                      disabled={loading}
                    />
                    <p id="cal-sma-short-hint" className="text-xs text-muted-foreground">短均线用多少根 K 线平均</p>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="cal-sma-long">长周期</Label>
                    <Input
                      id="cal-sma-long"
                      aria-describedby="cal-sma-long-hint"
                      type="number"
                      value={smaLong}
                      onChange={(e) => setSmaLong(e.target.value)}
                      disabled={loading}
                    />
                    <p id="cal-sma-long-hint" className="text-xs text-muted-foreground">长均线用多少根 K 线平均</p>
                  </div>
                </>
              )}

              {strategy === 'rsi_strategy' && (
                <>
                  <div className="space-y-2">
                    <Label htmlFor="cal-rsi-period">RSI 周期</Label>
                    <Input
                      id="cal-rsi-period"
                      aria-describedby="cal-rsi-period-hint"
                      type="number"
                      value={rsiPeriod}
                      onChange={(e) => setRsiPeriod(e.target.value)}
                      disabled={loading}
                    />
                    <p id="cal-rsi-period-hint" className="text-xs text-muted-foreground">RSI 用多少根 K 线计算</p>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="cal-rsi-ob">超买阈值</Label>
                    <Input
                      id="cal-rsi-ob"
                      aria-describedby="cal-rsi-ob-hint"
                      type="number"
                      value={rsiOverbought}
                      onChange={(e) => setRsiOverbought(e.target.value)}
                      disabled={loading}
                    />
                    <p id="cal-rsi-ob-hint" className="text-xs text-muted-foreground">RSI 高于此值视为超买</p>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="cal-rsi-os">超卖阈值</Label>
                    <Input
                      id="cal-rsi-os"
                      aria-describedby="cal-rsi-os-hint"
                      type="number"
                      value={rsiOversold}
                      onChange={(e) => setRsiOversold(e.target.value)}
                      disabled={loading}
                    />
                    <p id="cal-rsi-os-hint" className="text-xs text-muted-foreground">RSI 低于此值视为超卖</p>
                  </div>
                </>
              )}

              {strategy === 'macd_strategy' && (
                <>
                  <div className="space-y-2">
                    <Label htmlFor="cal-fast">快线 EMA</Label>
                    <Input
                      id="cal-fast"
                      aria-describedby="cal-fast-hint"
                      type="number"
                      value={fastPeriod}
                      onChange={(e) => setFastPeriod(e.target.value)}
                      disabled={loading}
                    />
                    <p id="cal-fast-hint" className="text-xs text-muted-foreground">快线用多少根 K 线平均</p>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="cal-slow">慢线 EMA</Label>
                    <Input
                      id="cal-slow"
                      aria-describedby="cal-slow-hint"
                      type="number"
                      value={slowPeriod}
                      onChange={(e) => setSlowPeriod(e.target.value)}
                      disabled={loading}
                    />
                    <p id="cal-slow-hint" className="text-xs text-muted-foreground">慢线用多少根 K 线平均</p>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="cal-signal">信号线 EMA</Label>
                    <Input
                      id="cal-signal"
                      aria-describedby="cal-signal-hint"
                      type="number"
                      value={signalPeriod}
                      onChange={(e) => setSignalPeriod(e.target.value)}
                      disabled={loading}
                    />
                    <p id="cal-signal-hint" className="text-xs text-muted-foreground">信号线用多少根 K 线平均</p>
                  </div>
                </>
              )}

              {strategy === 'technical_score' && (
                <div className="space-y-2">
                  <Label htmlFor="cal-score-threshold">信号分数阈值</Label>
                  <Input
                    id="cal-score-threshold"
                    type="number"
                    value={scoreThreshold}
                    onChange={(e) => setScoreThreshold(e.target.value)}
                    disabled={loading}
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
                  正在校准...
                </>
              ) : (
                <>
                  <Target className="mr-2 h-4 w-4" />
                  开始校准
                </>
              )}
            </Button>
                    <ElapsedNote active={loading} />
        </form>
        </CardContent>
      </Card>

      {result && <CalibrationResult result={result} />}
    </div>
  )
}

interface CalibrationResultProps {
  result: CalibrateResponse
}

function CalibrationResult({ result }: CalibrationResultProps) {
  const horizonKeys = Object.keys(result.by_horizon)
    .map(Number)
    .sort((a, b) => a - b)

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center justify-between">
          <span>校准结果</span>
          <span className="text-sm font-normal text-muted-foreground">
            {result.entries_total} 次入场 · {formatParamsZh(result.params)}
          </span>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-6">
        {horizonKeys.map((h) => (
          <HorizonBlock key={h} horizon={h} block={result.by_horizon[String(h)]} />
        ))}
        <div className="text-xs text-muted-foreground pt-2 border-t">
          命中 = 前向 close-to-close 收益跑赢基准（未填基准时 = 绝对收益为正）；Wilson 下界按
          95% 置信把命中率往保守侧折减——样本越小折得越狠。
        </div>
      </CardContent>
    </Card>
  )
}

function HorizonBlock({ horizon, block }: { horizon: number; block: CalibrationHorizon }) {
  const verdict = calibrationVerdict(block.hit_rate, block.wilson_lower)
  const years = Object.keys(block.by_year).sort()

  return (
    <div className="space-y-3">
      <div className="flex items-baseline justify-between">
        <div className="text-sm font-medium">持有 {horizon} 个交易日</div>
        <div className={`text-sm font-semibold ${verdict.cls}`}>{verdict.text}</div>
      </div>

      {block.hit_rate === null ? (
        <div className="text-sm text-muted-foreground">
          该视野内没有足够成熟的前向事件——如实显示而非按 0 计
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="p-3 bg-muted/50 rounded-lg">
              <div className="text-xs text-muted-foreground">命中率</div>
              <div className="text-lg font-bold">{(block.hit_rate * 100).toFixed(1)}%</div>
            </div>
            <div className="p-3 bg-muted/50 rounded-lg">
              <div className="text-xs text-muted-foreground">Wilson 下界</div>
              <div className="text-lg font-bold">
                {block.wilson_lower === null ? '—' : `${(block.wilson_lower * 100).toFixed(1)}%`}
              </div>
            </div>
            <div className="p-3 bg-muted/50 rounded-lg">
              <div className="text-xs text-muted-foreground">事件数</div>
              <div className="text-lg font-bold">{block.events}</div>
            </div>
            <div className="p-3 bg-muted/50 rounded-lg">
              <div className="text-xs text-muted-foreground">平均前向收益</div>
              <div
                className={`text-lg font-bold ${(block.avg_forward_return ?? 0) >= 0 ? 'text-green-500' : 'text-red-500'}`}
              >
                {block.avg_forward_return === undefined
                  ? '—'
                  : formatSignedPercent(block.avg_forward_return)}
              </div>
            </div>
          </div>

          {years.length > 0 && (
            <ScrollRegion className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b text-left text-muted-foreground">
                    <th scope="col" className="py-2 pr-4 font-medium">年份</th>
                    <th scope="col" className="py-2 pr-4 font-medium">事件数</th>
                    <th scope="col" className="py-2 pr-4 font-medium">命中率</th>
                  </tr>
                </thead>
                <tbody>
                  {years.map((y) => (
                    <tr key={y} className="border-b">
                      <td className="py-2 pr-4">{y}</td>
                      <td className="py-2 pr-4">{block.by_year[y].events}</td>
                      <td
                        className={`py-2 pr-4 font-medium ${hitRateColor(block.by_year[y].hit_rate)}`}
                      >
                        {(block.by_year[y].hit_rate * 100).toFixed(1)}%
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollRegion>
          )}
        </>
      )}
    </div>
  )
}

function hitRateColor(rate: number): string {
  if (rate > 0.5) return 'text-emerald-600 dark:text-emerald-400'
  if (rate < 0.5) return 'text-red-500'
  return ''
}

