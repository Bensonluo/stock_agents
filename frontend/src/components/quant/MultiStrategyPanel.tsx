'use client'

import { draftCurrency, SubmittedConditions, useResearchRun } from './ResearchDraft'

import { useState } from 'react'
import { BarChart3, Loader2, Play } from 'lucide-react'
import { SavePlan } from '@/components/plans/SavePlan'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { ElapsedNote } from '@/components/ui/elapsed-note'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { allocationMethodZh } from '@/lib/allocation-method-zh'
import { sleeveNamer } from '@/lib/sleeve-names'
import { AdvancedSection } from './AdvancedSection'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  MAX_CUSTOM_SYMBOLS,
  QUANT_API,
  defaultStrategyIds,
  weightFreeAllocationMethods,
  type QuantBacktestResponse,
  type QuantCatalog,
} from '@/lib/quant-api'
import {
  CASH_FIELD,
  DEADBAND_BOUNDS,
  IMPACT_BOUNDS,
  readImpactCoeff,
  readInitialCash,
  readOrderRuleFields,
  type OrderRuleNumbers,
} from '@/lib/run-rules'
import { CapitalFitNote } from './CapitalFitNote'
import { CashTargetNote } from './CashTargetNote'
import { DrawdownEpisodesTable } from './DrawdownEpisodesTable'
import { EndOfRunNote } from './EndOfRunNote'
import { benchmarkGroups } from './benchmarkGroups'
import { MetricCardGroups } from './MetricCardGroups'
import { OmegaCurveChart } from './OmegaCurveChart'
import { PeriodExtremesTable } from './PeriodExtremesTable'
import { WinPeriodsTable } from './WinPeriodsTable'
import { PeriodReturnTable } from './PeriodReturnTable'
import { RollingBetaChart } from './RollingBetaChart'
import { monteCarloCards } from './monteCarloCards'
import { sharpeBandCard } from './sharpeBand'
import {
  commonSenseCard,
  kellyCard,
  omegaCard,
  shapeCards,
  tailRiskCards,
} from './sharpeConfidence'
import { smartSharpeCards } from './smartSharpe'
import { ExposureChart } from './ExposureChart'
import { RollingSharpeChart } from './RollingSharpeChart'
import { RollingVolatilityChart } from './RollingVolatilityChart'
import { RebalanceNeighboursNote } from './RebalanceNeighboursNote'
import { SinceFirstTargetNote } from './SinceFirstTargetNote'
import { SleeveSignalNote } from './SleeveSignalNote'
import { FIT_TARGET_HINT, FitTargetCheckbox } from './FitTargetCheckbox'
import { FundamentalsMetaBanner } from './FundamentalsMetaBanner'
import { IndexMembershipNote } from './IndexMembershipNote'
import { ResearchDataCoverageNote } from './ResearchDataCoverageNote'
import { researchDataDisclosure } from '@/lib/research-data-disclosure'
import { LotFitNote } from './LotFitNote'
import { MinimumTradeNote } from './MinimumTradeNote'
import { ProviderBackoffNote } from './ProviderBackoffNote'
import { UnpricedTailNote } from './UnpricedTailNote'
import { RunRulesNote } from './RunRulesNote'
import { SelectionBufferNote } from './SelectionBufferNote'
import { trackRecordReading } from '@/lib/track-record'
import { extremeReading, readRollingExtremes } from '@/lib/rolling-extremes'
import { readRollingQuarter, readRollingYear, rollingReading } from '@/lib/rolling-windows'
import {
  SELECTION_BUFFER_BOUNDS,
  readSelectionBuffer,
} from '@/lib/selection-buffer'
import { ResearchLinks } from './ResearchLinks'
import { SectorNeutralizationNote } from './SectorNeutralizationNote'
import { RunPreview } from './RunPreview'
import { UniverseSelect } from './UniverseSelect'
import { universeMarket } from './universe-options'
import {
  CorrelationMatrixTable,
  DrawdownChart,
  EquityBenchmarkChart,
  SleeveWeightsChart,
} from './QuantCharts'
import { fmtNum, fmtPct, parseSymbols } from './format'
import { ScrollRegion } from '@/components/ui/scroll-region'
import { ChosenDescriptions } from './ChosenDescriptions'
import { groupDigits } from '@/lib/format'

// The backtest form's number fields as text, as the form holds them.
interface NumberFields {
  initialCash: string
  targetVol: string
  impactCoeff: string
  turnoverDeadband: string
  minTrade: string
  cashBuffer: string
}

/** The same fields as numbers, once each is a value the backend takes. */
interface Numbers {
  cash: number
  vol: number
  impact: number
  orderRules: OrderRuleNumbers
}

/**
 * The form's number fields read once, or the line that says why one of them cannot
 * run. The request sends what was checked.
 */
function readNumberFields(fields: NumberFields): Numbers | string {
  // The cash and the impact coefficient are read as the walk-forward form reads them.
  const cash = readInitialCash(fields.initialCash)
  if (typeof cash === 'string') return cash
  const vol = Number.parseFloat(fields.targetVol)
  if (!Number.isFinite(vol) || vol < 0.02 || vol > 1) {
    return '目标年化波动率需在 0.02 到 1.00 之间。'
  }
  const impact = readImpactCoeff(fields.impactCoeff)
  if (typeof impact === 'string') return impact
  // The three order rules a paper account trades under.
  const orderRules = readOrderRuleFields(fields)
  if (typeof orderRules === 'string') return orderRules
  return { cash, vol, impact, orderRules }
}

// The longest stretch the equity spent below its own peak, in bars, and the
// stretch still open at the last bar when there is one.
function underwaterReading(metrics: Record<string, number | null>): string {
  const longest = metrics.longest_underwater_bars
  if (longest == null) return '—'
  const ending = metrics.ending_underwater_bars ?? 0
  return ending > 0 ? `${longest} bars (${ending} open at the end)` : `${longest} bars`
}

export function MultiStrategyPanel({ catalog }: { catalog: QuantCatalog }) {
  const universeIds = Object.keys(catalog.universes)
  const nameOf = sleeveNamer(catalog.strategies)
  const [universe, setUniverse] = useState(universeIds[0] || 'us_core_leaders')
  const [customSymbols, setCustomSymbols] = useState('')
  const [period, setPeriod] = useState<'6mo' | '1y' | '2y' | '5y'>('2y')
  const [selectedStrategies, setSelectedStrategies] = useState<string[]>(
    defaultStrategyIds(catalog.strategies)
  )
  // A backtest request carries no fixed sleeve weights, so "static" (which needs them
  // and is rejected by the allocator) is not offered.
  const allocationMethods = weightFreeAllocationMethods(catalog.allocation_methods)
  const [allocationMethod, setAllocationMethod] = useState(
    allocationMethods.includes('risk_parity') ? 'risk_parity' : allocationMethods[0] || 'equal'
  )
  const [rebalanceFreq, setRebalanceFreq] = useState<'daily' | 'weekly' | 'biweekly' | 'monthly'>('monthly')
  const [regimeTilts, setRegimeTilts] = useState(true)
  const [targetVol, setTargetVol] = useState('0.12')
  const [impactCoeff, setImpactCoeff] = useState('0.5')
  const [initialCash, setInitialCash] = useState('1000000')
  // The three order rules a paper account trades under; 0 leaves a backtest without the
  // last two. The backend holds a backtest to a 1 % deadband unless a request names one,
  // so the form starts there and sends it in so many words.
  const [turnoverDeadband, setTurnoverDeadband] = useState('0.01')
  const [minTrade, setMinTrade] = useState('0')
  const [cashBuffer, setCashBuffer] = useState('0')
  const [fitTargetToCapital, setFitTargetToCapital] = useState(false)
  const [rebalanceNeighbours, setRebalanceNeighbours] = useState(false)
  const [exportInputs, setExportInputs] = useState(false)
  // The selection buffer in share terms; 0 is the plain top-k.
  const [selectionBuffer, setSelectionBuffer] = useState('0')
  const cashUnit = draftCurrency(parseSymbols(customSymbols), universeMarket(catalog, universe))
  const { run, loading, error, setError, result, submitted, notice, resultKey, transfer } = useResearchRun<QuantBacktestResponse>(
    'backtest',
    { universe, customSymbols, period, rebalanceFreq, initialCash, impactCoeff, turnoverDeadband, minTrade, cashBuffer, fitTargetToCapital, exportInputs, strategies: selectedStrategies },
    (from) => {
      setUniverse(from.universe)
      setCustomSymbols(from.customSymbols)
      setPeriod(from.period)
      if (from.rebalanceFreq !== undefined) setRebalanceFreq(from.rebalanceFreq)
      if (from.initialCash !== undefined) setInitialCash(from.initialCash)
      if (from.impactCoeff !== undefined) setImpactCoeff(from.impactCoeff)
      if (from.turnoverDeadband !== undefined) setTurnoverDeadband(from.turnoverDeadband)
      if (from.minTrade !== undefined) setMinTrade(from.minTrade)
      if (from.cashBuffer !== undefined) setCashBuffer(from.cashBuffer)
      if (from.fitTargetToCapital !== undefined) setFitTargetToCapital(from.fitTargetToCapital)
      if (from.exportInputs !== undefined) setExportInputs(from.exportInputs)
    },
    [regimeTilts, targetVol, allocationMethod, rebalanceNeighbours, selectionBuffer],
  )

  const toggleStrategy = (id: string) => {
    setSelectedStrategies((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    )
  }

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedStrategies.length) {
      setError('请至少选择一个策略。')
      return
    }
    const numbers = readNumberFields({
      initialCash,
      targetVol,
      impactCoeff,
      turnoverDeadband,
      minTrade,
      cashBuffer,
    })
    const buffer = readSelectionBuffer(selectionBuffer)
    if (typeof buffer === 'string') {
      setError(buffer)
      return
    }
    if (typeof numbers === 'string') {
      setError(numbers)
      return
    }
    const parsedSymbols = parseSymbols(customSymbols)
    if (parsedSymbols.length > MAX_CUSTOM_SYMBOLS) {
      setError(`自定义代码最多 ${MAX_CUSTOM_SYMBOLS} 个。`)
      return
    }

    await run(() => QUANT_API.runBacktest({
      ...(parsedSymbols.length ? { symbols: parsedSymbols } : { universe }),
      period,
      strategies: selectedStrategies,
      allocation_method: allocationMethod,
      rebalance_freq: rebalanceFreq,
      regime_tilts: regimeTilts,
      target_vol: numbers.vol,
      initial_cash: numbers.cash,
      impact_coeff: numbers.impact,
      turnover_deadband: numbers.orderRules.turnoverDeadband,
      min_trade_notional: numbers.orderRules.minTrade,
      cash_buffer_pct: numbers.orderRules.cashBuffer,
      fit_target_to_capital: fitTargetToCapital,
      selection_buffer: buffer,
      ...(rebalanceNeighbours ? { rebalance_neighbours: true } : {}),
      ...(exportInputs ? { export_inputs: true } : {}),
    }), '组合回测失败')
  }

  const sleeveNames = result?.sleeve_attribution ? Object.keys(result.sleeve_attribution.sleeves) : []
  const sortedWeights = result
    ? Object.entries(result.latest_weights).sort((a, b) => b[1] - a[1])
    : []

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <BarChart3 className="h-4 w-4 text-primary" />
            组合回测
          </CardTitle>
          <CardDescription>
            在一个股票池上把几个策略组合起来跑：收盘出信号、下一根开盘成交，计入整手、T+1 与涨跌停限制和冲击成本，并拆出每个策略的贡献。
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleRun} className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <UniverseSelect
                id="ms-universe"
                label="股票池"
                value={universe}
                onValue={setUniverse}
                catalog={catalog}
                showMarket
              />
              <div className="space-y-1.5">
                <Label htmlFor="ms-symbols">自定义代码(选填)</Label>
                <Input
                  id="ms-symbols"
                  placeholder="XLK, XLF, TLT, GLD..."
                  value={customSymbols}
                  onChange={(e) => setCustomSymbols(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="ms-allocator">资金分配方式</Label>
                <select
                  id="ms-allocator"
                  value={allocationMethod}
                  onChange={(e) => setAllocationMethod(e.target.value)}
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                >
                  {allocationMethods.map((m) => (
                    <option key={m} value={m}>
                      {allocationMethodZh(m)}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="ms-freq">调仓频率</Label>
                <select
                  id="ms-freq"
                  value={rebalanceFreq}
                  onChange={(e) =>
                    setRebalanceFreq(e.target.value as 'daily' | 'weekly' | 'biweekly' | 'monthly')
                  }
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                >
                  <option value="daily">每日</option>
                  <option value="weekly">每周</option>
                  <option value="biweekly">双周</option>
                  <option value="monthly">每月</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <div className="space-y-1.5">
                <Label htmlFor="ms-period">历史窗口</Label>
                <select
                  id="ms-period"
                  value={period}
                  onChange={(e) => setPeriod(e.target.value as '6mo' | '1y' | '2y' | '5y')}
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                >
                  <option value="1y">近 1 年</option>
                  <option value="2y">近 2 年</option>
                  <option value="5y">近 5 年</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="ms-cash">初始资金（{cashUnit}）</Label>
                <Input
                  id="ms-cash"
                  type="number"
                  min={CASH_FIELD.min}
                  step={CASH_FIELD.step}
                  value={initialCash}
                  onChange={(e) => setInitialCash(e.target.value)}
                />
                {groupDigits(initialCash) && (
                  <p className="text-xs text-muted-foreground">即 {groupDigits(initialCash)}</p>
                )}
              </div>
            </div>

            <AdvancedSection summary="波动率目标、冲击成本与下单规则">
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <div className="space-y-1.5">
                <Label htmlFor="ms-vol">目标波动率(年化)</Label>
                <Input
                  id="ms-vol"
                  type="number"
                  min={0.02}
                  max={1}
                  step={0.01}
                  value={targetVol}
                  onChange={(e) => setTargetVol(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="ms-impact">冲击系数</Label>
                <Input
                  id="ms-impact"
                  type="number"
                  min={IMPACT_BOUNDS.min}
                  max={IMPACT_BOUNDS.max}
                  step={0.1}
                  value={impactCoeff}
                  onChange={(e) => setImpactCoeff(e.target.value)}
                />
                <p className="text-xs text-muted-foreground">
                  0 到 5，越大成交价越不利；0 即不计冲击成本。
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <div className="space-y-1.5">
                <Label htmlFor="ms-deadband">换手死区</Label>
                <Input
                  id="ms-deadband"
                  type="number"
                  min={DEADBAND_BOUNDS.min}
                  max={DEADBAND_BOUNDS.max}
                  step={DEADBAND_BOUNDS.step}
                  value={turnoverDeadband}
                  onChange={(e) => setTurnoverDeadband(e.target.value)}
                />
                <p className="text-xs text-muted-foreground">填小数，0.01 即 1%。</p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="ms-min-trade">最小交易金额</Label>
                <Input
                  id="ms-min-trade"
                  type="number"
                  min={0}
                  step={100}
                  value={minTrade}
                  onChange={(e) => setMinTrade(e.target.value)}
                />
                <p className="text-xs text-muted-foreground">按资金同一种货币计，0 即不设；低于它的订单不下，平仓除外。</p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="ms-cash-buffer">现金缓冲</Label>
                <Input
                  id="ms-cash-buffer"
                  type="number"
                  min={0}
                  max={0.99}
                  step={0.001}
                  value={cashBuffer}
                  onChange={(e) => setCashBuffer(e.target.value)}
                />
                <p className="text-xs text-muted-foreground">填小数，0.01 即 1%。</p>
              </div>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="ms-selection-buffer">选股缓冲</Label>
              <Input
                id="ms-selection-buffer"
                type="number"
                min={SELECTION_BUFFER_BOUNDS.min}
                max={SELECTION_BUFFER_BOUNDS.max}
                step={SELECTION_BUFFER_BOUNDS.step}
                value={selectionBuffer}
                onChange={(e) => setSelectionBuffer(e.target.value)}
              />
              <p className="text-xs text-muted-foreground">填小数，0.1 即 10%。</p>
            </div>

            <FitTargetCheckbox
              id="ms-fit"
              checked={fitTargetToCapital}
              onChecked={setFitTargetToCapital}
              hint={FIT_TARGET_HINT}
            />

            <div className="space-y-1">
              <label htmlFor="ms-neighbours" className="flex items-center gap-2 text-xs text-muted-foreground cursor-pointer">
                <input
                  id="ms-neighbours"
                  type="checkbox"
                  checked={rebalanceNeighbours}
                  onChange={(event) => setRebalanceNeighbours(event.target.checked)}
                />
                同时对比其他调仓频率
              </label>
              <p className="text-xs text-muted-foreground">
                按另外三个调仓频率各跑一次同一组合，把各自的夏普比率并排给出。耗时更长，每日调仓最慢。
              </p>
            </div>

            </AdvancedSection>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-sm font-medium leading-none">
                  策略组合({selectedStrategies.length} 个启用)
                </span>
                <label className="flex items-center gap-2 text-xs text-muted-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={regimeTilts}
                    onChange={(e) => setRegimeTilts(e.target.checked)}
                  />
                  按市场状态做平滑倾斜
                </label>
              </div>
              <div className="flex flex-wrap gap-2">
                {catalog.strategies.map((s) => {
                  const active = selectedStrategies.includes(s.id)
                  return (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => toggleStrategy(s.id)}
                      title={s.description_zh ?? s.description}
                      aria-pressed={active}
                      className={`px-3 py-1.5 rounded-md text-xs border transition-colors ${
                        active
                          ? 'bg-primary text-primary-foreground border-primary'
                          : 'bg-background text-muted-foreground border-border hover:bg-muted'
                      }`}
                    >
                      {s.name_zh ?? s.name}
                    </button>
                  )
                })}
              </div>
              {/* The description each button states on hover is written here too, for a phone. */}
              <ChosenDescriptions
                label="已选策略的说明"
                items={catalog.strategies
                  .filter((s) => selectedStrategies.includes(s.id))
                  .map((s) => ({ key: s.id, name: s.name_zh ?? s.name, description: s.description_zh ?? s.description }))}
              />
            </div>

            {error && (
              <div role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
                {error}
              </div>
            )}

            <p className="text-sm text-muted-foreground">
              快速试算只保留结果。准备模拟时勾选保存输入，再保存为方案，按账户条件预览。公开体验可查看合成示例，无法绑定账户。
            </p>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <Button type="submit" disabled={loading}>
                {loading ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Play className="mr-2 h-4 w-4" />}
                开始组合回测
              </Button>
              <label htmlFor="ms-export-inputs" className="flex items-center gap-2 text-sm text-muted-foreground cursor-pointer">
                <input id="ms-export-inputs" type="checkbox" checked={exportInputs} onChange={(event) => setExportInputs(event.target.checked)} />
                保存本次输入，供方案复算
              </label>
            </div>
            <ElapsedNote active={loading} />
          </form>
        </CardContent>
      </Card>

      <RunPreview show={!result && !loading && !error}>
        组合净值与基准、收益和风险的指标卡、最深回撤区间与各策略在下跌中的贡献、各策略的资金占比，以及期末持仓。
      </RunPreview>

      {notice && <p role="status" className="text-sm text-amber-700">{notice}</p>}
      {result && (
        <div key={resultKey} className="space-y-6">
          {submitted && <SubmittedConditions draft={submitted} market={result.data_meta.market} catalog={catalog} />}
          {transfer && <Button type="button" variant="outline" onClick={transfer}>沿用条件做前推</Button>}
          <SavePlan experimentId={result.experiment_id} />
          <FundamentalsMetaBanner dataMeta={result.data_meta} />
          <IndexMembershipNote membership={result.data_meta.membership} />
          <ResearchDataCoverageNote dataMeta={result.data_meta} />
          <ProviderBackoffNote backoff={result.data_meta.provider_backoff} />
          <UnpricedTailNote tail={result.data_meta.unpriced_tail_bars} />
          <RunRulesNote rules={result.manifest.config} />
          <SectorNeutralizationNote summary={result.sector_neutralization} />
          <SelectionBufferNote selectionBuffer={result.selection_buffer} nameOf={nameOf} />
          <LotFitNote lotFit={result.lot_fit} manifest={result.manifest} />
          <CapitalFitNote capitalFit={result.capital_fit} manifest={result.manifest} />
          <MinimumTradeNote lotFit={result.lot_fit} />
          <CashTargetNote lotFit={result.lot_fit} />
          <EndOfRunNote result={result} />
          <SinceFirstTargetNote result={result} />
          <RebalanceNeighboursNote result={result} />
          <MetricCardGroups
            exportNotes={researchDataDisclosure(result.data_meta)}
            exportName="quant-backtest-metrics.csv"
            columns="grid-cols-2 lg:grid-cols-4"
            groups={[
              {
                title: 'Returns',
                cards: [
                  { label: 'Total Return', value: fmtPct(result.metrics.total_return, 2) },
                  { label: 'CAGR', value: fmtPct(result.metrics.cagr, 2) },
                  {
                    label: 'Positive 3M Windows',
                    value: rollingReading(readRollingQuarter(result.metrics)),
                  },
                  {
                    label: 'Positive 1Y Windows',
                    value: rollingReading(readRollingYear(result.metrics)),
                  },
                  // The best and the worst quarter-length window, each with the day it ended.
                  {
                    label: 'Best 3M Window',
                    value: extremeReading(readRollingExtremes(result.metrics, 63), 'best'),
                  },
                  {
                    label: 'Worst 3M Window',
                    value: extremeReading(readRollingExtremes(result.metrics, 63), 'worst'),
                  },
                  {
                    label: 'Best 1Y Window',
                    value: extremeReading(readRollingExtremes(result.metrics, 252), 'best'),
                  },
                  {
                    label: 'Worst 1Y Window',
                    value: extremeReading(readRollingExtremes(result.metrics, 252), 'worst'),
                  },
                ],
              },
              {
                title: 'Risk-Adjusted',
                cards: [
                  { label: 'Sharpe', value: fmtNum(result.metrics.sharpe, 2) },
                  { label: 'Sortino', value: fmtNum(result.metrics.sortino, 2) },
                  omegaCard(result.metrics.omega_ratio),
                  kellyCard(result.metrics.kelly_fraction),
                  commonSenseCard(result.metrics.common_sense_ratio),
                  // The 5th to the 95th percentile of the Sharpe read over resamples of the run.
                  ...sharpeBandCard(result.metrics.sharpe_band),
                  ...smartSharpeCards(result.metrics),
                  { label: 'Martin', value: fmtNum(result.metrics.martin_ratio, 2) },
                  { label: 'Min Track Record', value: trackRecordReading(result.metrics) },
                  // The probability the Sharpe reads above zero over the bars the run has.
                  { label: 'Prob. Sharpe > 0', value: fmtPct(result.metrics.sharpe_above_zero_prob, 1) },
                  // The R-squared of a line fitted to the log equity; a run that cannot state it reads a dash.
                  { label: 'Stability', value: fmtNum(result.metrics.stability, 2) },
                  {
                    // The 95th percentile return over the size of the 5th percentile one; a run
                    // whose 5th percentile does not lose states none.
                    label: 'Tail Ratio 95/5',
                    value: result.metrics.tail_ratio != null ? `${result.metrics.tail_ratio.toFixed(2)}x` : '—',
                  },
                  // The daily VaR beside the expected shortfall of the same tail.
                  ...tailRiskCards(result.metrics),
                  // The shape behind the Sharpe readings: skew and excess kurtosis.
                  ...shapeCards(result.metrics),
                ],
              },
              {
                title: 'Drawdown',
                cards: [
                  { label: 'Max Drawdown', value: fmtPct(result.metrics.max_drawdown, 2) },
                  { label: 'Longest Underwater', value: underwaterReading(result.metrics) },
                  {
                    label: 'Ulcer Index',
                    value:
                      result.metrics.ulcer_index != null
                        ? fmtPct(result.metrics.ulcer_index, 2)
                        : '—',
                  },
                  ...monteCarloCards(result.metrics.monte_carlo),
                  // The return over the deepest fall, and over the losing months; not annualized.
                  { label: 'Recovery Factor', value: fmtNum(result.metrics.recovery_factor, 2) },
                  { label: 'Gain-to-Pain (Monthly)', value: fmtNum(result.metrics.gain_to_pain_ratio, 2) },
                ],
              },
              {
                title: 'Book',
                cards: [
                  {
                    label: 'Diversification',
                    value:
                      result.sleeve_attribution?.diversification_ratio != null
                        ? `${result.sleeve_attribution.diversification_ratio.toFixed(2)}x`
                        : '—',
                  },
                ],
              },
              ...benchmarkGroups(result.metrics),
            ]}
          />

          <DrawdownEpisodesTable episodes={result.drawdown_episodes} nameOf={nameOf} />

          <Card>
            <CardContent className="p-6 space-y-6">
              <EquityBenchmarkChart data={result.equity_curve} />
              <DrawdownChart data={result.equity_curve} />
              <RollingSharpeChart points={result.equity_curve} />
              <RollingVolatilityChart points={result.equity_curve} />
              <ExposureChart points={result.equity_curve} firstTargetDate={result.lot_fit?.first_target_date ?? null} />
              <RollingBetaChart points={result.equity_curve} />
              <PeriodReturnTable points={result.equity_curve} />
              <WinPeriodsTable metrics={result.metrics} />
              <PeriodExtremesTable metrics={result.metrics} />
              <OmegaCurveChart metrics={result.metrics} />
              {result.sleeve_weights_history.length > 0 && (
                <SleeveWeightsChart
                  history={result.sleeve_weights_history}
                  sleeveNames={sleeveNames}
                  labels={sleeveNames.map(nameOf)}
                />
              )}
            </CardContent>
          </Card>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {result.sleeve_attribution && (
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">各策略的贡献</CardTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  <ScrollRegion className="overflow-x-auto rounded-lg border border-border">
                    <table className="w-full text-xs">
                      <thead className="bg-muted/50">
                        <tr>
                          <th scope="col" className="px-3 py-2 text-left font-medium">策略</th>
                          <th scope="col" className="px-2.5 py-2 text-right font-medium">平均权重</th>
                          <th scope="col" className="px-2.5 py-2 text-right font-medium">年化收益</th>
                          <th scope="col" className="px-2.5 py-2 text-right font-medium">年化波动</th>
                          <th scope="col" className="px-2.5 py-2 text-right font-medium">夏普比率</th>
                          <th scope="col" className="px-2.5 py-2 text-right font-medium">贡献</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(result.sleeve_attribution.sleeves).map(([name, s]) => (
                          <tr key={name} className="border-t border-border">
                            <td className="px-3 py-2 font-medium text-foreground">{nameOf(name)}</td>
                            <td className="px-2.5 py-2 text-right font-mono">{fmtPct(s.avg_weight, 1)}</td>
                            <td className="px-2.5 py-2 text-right font-mono">{fmtPct(s.annualized_return, 2)}</td>
                            <td className="px-2.5 py-2 text-right font-mono">{fmtPct(s.annualized_volatility, 2)}</td>
                            <td className="px-2.5 py-2 text-right font-mono">{fmtNum(s.sharpe, 2)}</td>
                            <td className="px-2.5 py-2 text-right font-mono">
                              {fmtPct(s.cumulative_return_contribution, 2)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </ScrollRegion>
                  <SleeveSignalNote sleeves={result.sleeve_attribution.sleeves} nameOf={nameOf} />
                  <CorrelationMatrixTable
                    matrix={result.sleeve_attribution.correlation_matrix}
                    title="各策略收益的相关性"
                    nameOf={nameOf}
                    cornerLabel="策略"
                  />
                </CardContent>
              </Card>
            )}

            <Card>
              <CardHeader>
                <CardTitle className="text-base">摩擦成本与期末持仓</CardTitle>
              </CardHeader>
              <CardContent className="space-y-5">
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div className="rounded-md border border-border p-3">
                    <div className="text-muted-foreground">佣金与税费</div>
                    <div className="mt-1 text-sm font-mono font-semibold">
                      {result.cost_attribution.total_commission_and_tax.toLocaleString(undefined, {
                        maximumFractionDigits: 2,
                      })}
                    </div>
                  </div>
                  <div className="rounded-md border border-border p-3">
                    <div className="text-muted-foreground">滑点与冲击成本</div>
                    <div className="mt-1 text-sm font-mono font-semibold">
                      {(
                        result.cost_attribution.total_slippage_cost +
                        result.cost_attribution.total_impact_cost
                      ).toLocaleString(undefined, { maximumFractionDigits: 2 })}
                    </div>
                  </div>
                  <div className="rounded-md border border-border p-3">
                    <div className="text-muted-foreground">摩擦成本占期初资金</div>
                    <div className="mt-1 text-sm font-mono font-semibold">
                      {result.cost_attribution.friction_bps_of_initial_equity.toFixed(1)} bps
                    </div>
                  </div>
                  <div className="rounded-md border border-border p-3">
                    <div className="text-muted-foreground">成交与被拦截</div>
                    <div className="mt-1 text-sm font-mono font-semibold">
                      {result.trades_total} 笔成交 / {result.blocked_orders_total} 笔被拦截
                    </div>
                  </div>
                </div>

                {sortedWeights.length > 0 && (
                  <div className="space-y-2">
                    <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                      期末持仓权重
                    </h4>
                    <div className="flex flex-wrap gap-1.5">
                      {sortedWeights.map(([sym, wt]) => (
                        <span key={sym} className="inline-flex items-center gap-1.5">
                          <Badge variant="secondary" className="font-mono">
                            {sym} {(wt * 100).toFixed(1)}%
                          </Badge>
                          <ResearchLinks symbol={sym} />
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                <div className="rounded-md bg-muted/40 p-3 text-xs font-mono text-muted-foreground space-y-1">
                  <div>
                    数据指纹(SHA-256):
                    <span className="text-foreground break-all">
                      {String(result.manifest.data_sha256 || '—')}
                    </span>
                  </div>
                  <div>
                    代码版本： <span className="text-foreground">{String(result.manifest.code_commit || '—')}</span>
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </div>
  )
}
