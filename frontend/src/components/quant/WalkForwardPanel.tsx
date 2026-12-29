'use client'

import { draftCurrency, SubmittedConditions, useResearchRun } from './ResearchDraft'

import { SavePlan } from '@/components/plans/SavePlan'

import { useState } from 'react'
import { Loader2, Repeat } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { ElapsedNote } from '@/components/ui/elapsed-note'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  QUANT_API,
  MAX_CUSTOM_SYMBOLS,
  defaultStrategyIds,
  type QuantCatalog,
  type WalkForwardFold,
  type WalkForwardResponse,
} from '@/lib/quant-api'
import {
  CASH_FIELD,
  DEADBAND_BOUNDS,
  FIT_CAP_BOUNDS,
  IMPACT_BOUNDS,
  readFitCap,
  readImpactCoeff,
  readInitialCash,
  readOrderRuleFields,
  type OrderRuleNumbers,
} from '@/lib/run-rules'
import { FIT_TARGET_HINT, FitTargetCheckbox } from './FitTargetCheckbox'
import { MAX_WALKFORWARD_CANDIDATES, expandCandidates, readBufferList } from '@/lib/selection-buffer'
import { FundamentalsMetaBanner } from './FundamentalsMetaBanner'
import { WalkForwardInputSnapshot } from './WalkForwardInputSnapshot'
import { WalkForwardArchive } from './WalkForwardArchive'
import { WalkForwardFactorCoverage } from './WalkForwardFactorCoverage'
import { WalkForwardTestCashNote, testCashNotes } from './WalkForwardTestCashNote'
import { benchmarkGroups } from './benchmarkGroups'
import { notRetainedZh } from '@/lib/reproducibility-zh'
import { DrawdownEpisodesTable } from './DrawdownEpisodesTable'
import { OmegaCurveChart } from './OmegaCurveChart'
import { PeriodExtremesTable } from './PeriodExtremesTable'
import { WinPeriodsTable } from './WinPeriodsTable'
import { MetricCardGroups } from './MetricCardGroups'
import { trackRecordReading } from '@/lib/track-record'
import { extremeReading, readRollingExtremes } from '@/lib/rolling-extremes'
import { readRollingQuarter, readRollingYear, rollingReading } from '@/lib/rolling-windows'
import { IndexMembershipNote } from './IndexMembershipNote'
import { ResearchDataCoverageNote } from './ResearchDataCoverageNote'
import { researchDataDisclosure } from '@/lib/research-data-disclosure'
import { ProviderBackoffNote } from './ProviderBackoffNote'
import { UnpricedTailNote } from './UnpricedTailNote'
import { RunRulesNote } from './RunRulesNote'
import { WalkForwardCadenceNote } from './WalkForwardCadenceNote'
import { WalkForwardComparisonNote, benchmarkMissingZh, calendarLabel } from './WalkForwardComparisonNote'
import { FoldConsistencyNote } from './FoldConsistencyNote'
import { readWalkForwardEfficiency, wfeLabel } from '../../lib/walk-forward-efficiency'
import { PboNote } from './PboNote'
import { sr0HurdleLabel } from '@/lib/walkforward-readout'
import { RunPreview } from './RunPreview'
import { UniverseSelect } from './UniverseSelect'
import { universeMarket } from './universe-options'
import { withOosBenchmark, withOosInitialEquity } from '@/lib/oos-benchmark-curve'
import { RollingBetaChart } from './RollingBetaChart'
import { RollingSharpeChart } from './RollingSharpeChart'
import { RollingVolatilityChart } from './RollingVolatilityChart'
import { monteCarloCards } from './monteCarloCards'
import { sharpeBandCard } from './sharpeBand'
import { smartSharpeCards } from './smartSharpe'
import {
  commonSenseCard,
  kellyCard,
  omegaCard,
  shapeCards,
  tailRatioCard,
  tailRiskCards,
} from './sharpeConfidence'
import { EquityBenchmarkChart } from './QuantCharts'
import { fmtNum, fmtPct, parseSymbols } from './format'
import { ScrollRegion } from '@/components/ui/scroll-region'
import { groupDigits } from '@/lib/format'

// Mirror the backend WalkForwardRequest field bounds so the browser blocks doomed
// requests before they leave (train 30..2000, test 10..500, purge/embargo 0..60).
const SPLIT_BOUNDS = {
  train: { min: 30, max: 2000 },
  test: { min: 10, max: 500 },
  purge: { min: 0, max: 60 },
  embargo: { min: 0, max: 60 },
} as const

// The walk-forward form's number fields as text, as the form holds them.
interface NumberFields {
  initialCash: string
  impactCoeff: string
  turnoverDeadband: string
  minTrade: string
  cashBuffer: string
  fitCap: string
  // The cap is the fit's: it is read with the fit on and left out with the fit off.
  fitTargetToCapital: boolean
}

/** The same fields as numbers, once each is a value the backend takes. */
interface Numbers {
  cash: number
  impact: number
  orderRules: OrderRuleNumbers
  // None when the fit is off, since the request then sends no cap.
  fitMaxWeight: number | null
}

/**
 * The form's number fields read once, or the line that says why one of them cannot
 * run. The request sends what was checked.
 */
function readNumberFields(fields: NumberFields): Numbers | string {
  const cash = readInitialCash(fields.initialCash)
  if (typeof cash === 'string') return cash
  const impact = readImpactCoeff(fields.impactCoeff)
  if (typeof impact === 'string') return impact
  // The three order rules a paper account trades under.
  const orderRules = readOrderRuleFields(fields)
  if (typeof orderRules === 'string') return orderRules
  const fitMaxWeight = fields.fitTargetToCapital ? readFitCap(fields.fitCap) : null
  if (typeof fitMaxWeight === 'string') return fitMaxWeight
  return { cash, impact, orderRules, fitMaxWeight }
}

type EligibilityInfo = NonNullable<WalkForwardFold['candidate_eligibility']>[string]

function EligibilityFailure({ info, catalog }: { info: EligibilityInfo; catalog?: QuantCatalog }) {
  const failure = info.first_invalid
  if (!failure) return null
  const strategy = catalog?.strategies.find((item) => item.id === failure.strategy)?.name_zh ?? failure.strategy
  const factors = failure.missing_factors.map((name) =>
    catalog?.factors.find((item) => item.name === name)?.name_zh ?? name
  )
  return (
    <span>
      {' '}· 首次异常 {failure.date} · 策略 {strategy}
      {factors.length > 0 && <> · 缺失因子 {factors.join('、')}</>}
      {typeof info.invalid_count === 'number' && <> · 共 {info.invalid_count} 次异常信号</>}
    </span>
  )
}

export function WalkForwardEligibilityNote({ folds, catalog }: { folds: WalkForwardFold[]; catalog?: QuantCatalog }) {
  const named = folds.filter((fold) => fold.candidate_eligibility)
  if (!named.length) return null
  const empty = named.filter((fold) => fold.status === 'no_eligible_candidate' || fold.status === 'no_rankable_candidate').length
  const missing = named.flatMap((fold) =>
    Object.entries(fold.candidate_eligibility ?? {})
      .filter(([, info]) => info.status !== 'eligible' || info.ranking === 'undefined_sharpe')
      .map(([name, info]) => ({ fold: fold.fold, name, ...info, displayStatus: info.ranking === 'undefined_sharpe' ? info.ranking : info.status }))
  )
  const reasons: Record<string, string> = {
    insufficient_history: '历史长度不足',
    missing_fundamentals: '缺少基本面数据',
    missing_factor_data: '部分因子缺少有效数据',
    no_valid_scores: '没有可用因子评分',
    no_tradable_assets: '没有可交易标的',
    undefined_sharpe: '训练期夏普无法计算',
  }
  return (
    <div role="note" aria-label="候选参评情况" className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
      <p>共 {named.length} 折，其中 {empty} 折没有可排名候选，未计入样本外曲线。</p>
      {missing.length > 0 && (
        <>
          <p>部分候选数据不足时，相关折的候选比较不完整，多重检验指标可能无法计算。</p>
          <ul className="mt-2 space-y-1">
            {missing.slice(0, 10).map((item) => (
              <li key={`${item.fold}-${item.name}`}>
                第 {item.fold + 1} 折 · {item.name} · {reasons[item.displayStatus] ?? item.displayStatus}（至少 {item.required_history} 根历史数据）
                <EligibilityFailure info={item} catalog={catalog} />
              </li>
            ))}
          </ul>
          {missing.length > 10 && <p>另有 {missing.length - 10} 条未参评记录未展开。</p>}
        </>
      )}
    </div>
  )
}

export function WalkForwardPanel({ catalog }: { catalog: QuantCatalog }) {
  const universeIds = Object.keys(catalog.universes)
  const candidatePool = [
    ...catalog.strategies.map((s) => ({ id: s.id, label: s.name_zh ?? s.name })),
    { id: 'multi_risk_parity', label: '多策略(风险平价)' },
    { id: 'multi_hrp', label: '多策略(HRP)' },
    { id: 'multi_fundamental_risk_parity', label: '多策略 + 基本面(CN PIT，风险平价)' },
  ]

  const [universe, setUniverse] = useState(universeIds[0] || 'us_core_leaders')
  const [customSymbols, setCustomSymbols] = useState('')
  const [period, setPeriod] = useState<'6mo' | '1y' | '2y' | '5y'>('2y')
  const [candidates, setCandidates] = useState<string[]>(
    defaultStrategyIds(catalog.strategies)
  )
  // Selection buffers to try beside each candidate, as a walk-forward trial of its own.
  const [bufferTrials, setBufferTrials] = useState('')
  const [trainBars, setTrainBars] = useState('160')
  const [testBars, setTestBars] = useState('50')
  const [purgeBars, setPurgeBars] = useState('5')
  const [embargoBars, setEmbargoBars] = useState('5')
  const [expanding, setExpanding] = useState(false)
  // What the backtest of a fold starts with and is costed at: the backend's own two, so
  // that a run sent from the form as it opens gets the run it had.
  const [initialCash, setInitialCash] = useState('1000000')
  const [impactCoeff, setImpactCoeff] = useState('0.25')
  // The three order rules a paper account trades under; 0 leaves a walk-forward without them.
  // The deadband starts at 0 because a walk-forward that names none gets the run it had.
  const [turnoverDeadband, setTurnoverDeadband] = useState('0')
  const [minTrade, setMinTrade] = useState('0')
  const [cashBuffer, setCashBuffer] = useState('0')
  const [fitTargetToCapital, setFitTargetToCapital] = useState(false)
  const [rebalanceFreq, setRebalanceFreq] = useState<'daily' | 'weekly' | 'biweekly' | 'monthly'>('monthly')
  // The most one kept name may hold under the fit: the engine's own cap, 25 % of the equity.
  const [fitCap, setFitCap] = useState('0.25')
  const [estimatePbo, setEstimatePbo] = useState(false)
  const [exportInputs, setExportInputs] = useState(false)
  const cashUnit = draftCurrency(parseSymbols(customSymbols), universeMarket(catalog, universe))
  const { run, loading, error, setError, result, submitted, notice, resultKey } = useResearchRun<WalkForwardResponse>(
    'walkforward',
    { universe, customSymbols, period, rebalanceFreq, initialCash, impactCoeff, turnoverDeadband, minTrade, cashBuffer, fitTargetToCapital, exportInputs },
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
      if (from.strategies?.length) setCandidates(from.strategies)
    },
    [candidates, bufferTrials, trainBars, testBars, purgeBars, embargoBars, expanding, fitCap, estimatePbo],
  )

  const toggleCandidate = (id: string) => {
    setCandidates((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    )
  }

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!candidates.length) {
      setError('请至少选择一个候选策略。')
      return
    }
    const buffers = readBufferList(bufferTrials)
    if (typeof buffers === 'string') {
      setError(buffers)
      return
    }
    const named = expandCandidates(candidates, buffers)
    if (named.length > MAX_WALKFORWARD_CANDIDATES) {
      setError(
        `一次滚动前推检验最多尝试 ${MAX_WALKFORWARD_CANDIDATES} 个候选；这次共 ${named.length} 个。`,
      )
      return
    }
    const train = Number.parseInt(trainBars, 10)
    const test = Number.parseInt(testBars, 10)
    const purge = Number.parseInt(purgeBars, 10)
    const embargo = Number.parseInt(embargoBars, 10)
    const within = (value: number, bound: { min: number; max: number }) =>
      Number.isFinite(value) && value >= bound.min && value <= bound.max
    if (
      !within(train, SPLIT_BOUNDS.train) ||
      !within(test, SPLIT_BOUNDS.test) ||
      !within(purge, SPLIT_BOUNDS.purge) ||
      !within(embargo, SPLIT_BOUNDS.embargo)
    ) {
      setError(
        `Invalid split bounds: require train ${SPLIT_BOUNDS.train.min}-${SPLIT_BOUNDS.train.max}, ` +
          `test ${SPLIT_BOUNDS.test.min}-${SPLIT_BOUNDS.test.max}, ` +
          `purge/embargo ${SPLIT_BOUNDS.purge.min}-${SPLIT_BOUNDS.purge.max}.`
      )
      return
    }
    const numbers = readNumberFields({
      initialCash,
      impactCoeff,
      turnoverDeadband,
      minTrade,
      cashBuffer,
      fitCap,
      fitTargetToCapital,
    })
    if (typeof numbers === 'string') {
      setError(numbers)
      return
    }

    const parsedSymbols = parseSymbols(customSymbols)
    if (parsedSymbols.length > MAX_CUSTOM_SYMBOLS) {
      setError(`自定义代码最多 ${MAX_CUSTOM_SYMBOLS} 个。`)
      return
    }

    await run(() => QUANT_API.runWalkForward({
      ...(parsedSymbols.length ? { symbols: parsedSymbols } : { universe }),
      period,
      candidates: named,
      train_bars: train,
      test_bars: test,
      purge_bars: purge,
      embargo_bars: embargo,
      expanding,
      rebalance_freq: rebalanceFreq,
      initial_cash: numbers.cash,
      impact_coeff: numbers.impact,
      turnover_deadband: numbers.orderRules.turnoverDeadband,
      min_trade_notional: numbers.orderRules.minTrade,
      cash_buffer_pct: numbers.orderRules.cashBuffer,
      fit_target_to_capital: fitTargetToCapital,
      estimate_pbo: estimatePbo,
      ...(exportInputs ? { export_inputs: true } : {}),
      ...(numbers.fitMaxWeight === null ? {} : { fit_max_weight: numbers.fitMaxWeight }),
    }), '滚动前推检验失败')
  }

  const dsrProb = result?.deflated_sharpe?.dsr
  const wfe = result ? readWalkForwardEfficiency(result) : null
  // The stitched curve with the benchmark's path laid on, when the run states one
  const oosPoints = result
    ? withOosBenchmark(result.oos_equity, result.oos_benchmark_equity)
    : []
  const oosChartPoints = withOosInitialEquity(oosPoints, result?.oos_initial_equity)

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Repeat className="h-4 w-4 text-primary" />
            滚动前推检验
          </CardTitle>
          <CardDescription>
            把历史切成几段：在每段的训练区间里挑策略，再到紧随其后的样本外区间验证，训练与测试之间留出隔离与禁运窗口；多个候选一起比较时，用 Deflated Sharpe Ratio 校正多重检验的偏差。
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleRun} className="space-y-4">
            <p className="text-sm text-muted-foreground">
              每折用训练段选择候选，再在隔离后的测试段验证。沿用组合策略时逐个作为候选，组合配权、风控、选股缓冲不自动移植，拼接收益不代表固定方案。
              独立前推的冲击系数默认 0.25、换手死区 0，组合默认 0.5、1%。可在下方修改。
            </p>
            <div className="space-y-1.5">
              <Label htmlFor="wf-symbols">自定义代码（选填，优先于股票池）</Label>
              <Input id="wf-symbols" placeholder="600519、000001" value={customSymbols} onChange={(e) => setCustomSymbols(e.target.value)} />
            </div>
            <div className="grid grid-cols-1 md:grid-cols-7 gap-4">
              <div className="md:col-span-2">
                <UniverseSelect
                  id="wf-universe"
                  label="股票池"
                  value={universe}
                  onValue={setUniverse}
                  catalog={catalog}
                  showMarket
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-train">训练窗口 (bar 数)</Label>
                <Input id="wf-train" type="number" min={SPLIT_BOUNDS.train.min} max={SPLIT_BOUNDS.train.max} value={trainBars} onChange={(e) => setTrainBars(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-test">测试窗口 (bar 数)</Label>
                <Input id="wf-test" type="number" min={SPLIT_BOUNDS.test.min} max={SPLIT_BOUNDS.test.max} value={testBars} onChange={(e) => setTestBars(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-purge">隔离窗口 (bar 数)</Label>
                <Input id="wf-purge" type="number" min={SPLIT_BOUNDS.purge.min} max={SPLIT_BOUNDS.purge.max} value={purgeBars} onChange={(e) => setPurgeBars(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-embargo">禁运窗口 (bar 数)</Label>
                <Input id="wf-embargo" type="number" min={SPLIT_BOUNDS.embargo.min} max={SPLIT_BOUNDS.embargo.max} value={embargoBars} onChange={(e) => setEmbargoBars(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-freq">调仓频率</Label>
                <select
                  id="wf-freq"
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
                <Label htmlFor="wf-initial-cash">
                  初始资金（{cashUnit}）
                </Label>
                <Input
                  id="wf-initial-cash"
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
              <div className="space-y-1.5">
                <Label htmlFor="wf-impact">冲击系数</Label>
                <Input
                  id="wf-impact"
                  type="number"
                  min={IMPACT_BOUNDS.min}
                  max={IMPACT_BOUNDS.max}
                  step={0.01}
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
                <Label htmlFor="wf-deadband">换手死区</Label>
                <Input
                  id="wf-deadband"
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
                <Label htmlFor="wf-min-trade">最小交易金额</Label>
                <Input id="wf-min-trade" type="number" min={0} step={100} value={minTrade} onChange={(e) => setMinTrade(e.target.value)} />
                <p className="text-xs text-muted-foreground">按资金同一种货币计，0 即不设；低于它的订单不下，平仓除外。</p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-cash-buffer">现金缓冲</Label>
                <Input id="wf-cash-buffer" type="number" min={0} max={0.99} step={0.001} value={cashBuffer} onChange={(e) => setCashBuffer(e.target.value)}
                />
                <p className="text-xs text-muted-foreground">填小数，0.01 即 1%。</p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-fit-cap">资金适配上限</Label>
                <Input
                  id="wf-fit-cap"
                  type="number"
                  min={FIT_CAP_BOUNDS.min}
                  max={FIT_CAP_BOUNDS.max}
                  step={FIT_CAP_BOUNDS.step}
                  value={fitCap}
                  onChange={(e) => setFitCap(e.target.value)}
                />
                <p className="text-xs text-muted-foreground">填小数，0.25 即单只股票至多占资金的 25%。</p>
              </div>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="wf-buffer-trials">试用的选股缓冲</Label>
              <Input
                id="wf-buffer-trials"
                type="text"
                placeholder="留空则不试"
                value={bufferTrials}
                onChange={(e) => setBufferTrials(e.target.value)}
              />
              <p className="text-xs text-muted-foreground">
                填小数，用逗号分开，如 0.25, 0.5。每个取值给每个选中的候选各加一次试验。缓冲让横截面策略少换手：已持有的股票只要仍排在前 k×(1+缓冲) 名内就不换出。
              </p>
            </div>

            <div className="space-y-1">
              <label htmlFor="wf-pbo" className="flex items-center gap-2 text-xs text-muted-foreground cursor-pointer">
                <input
                  id="wf-pbo"
                  type="checkbox"
                  checked={estimatePbo}
                  onChange={(event) => setEstimatePbo(event.target.checked)}
                />
                估计回测过拟合概率(PBO)
              </label>
              <p className="text-xs text-muted-foreground">
                每一折都把所有候选拿到样本外跑一遍，而不只是该折选中的那个，所以更慢；读数以每折一个数据块为基础。
              </p>
            </div>

            <div className="space-y-1">
              <label htmlFor="wf-export-inputs" className="flex items-center gap-2 text-xs text-muted-foreground cursor-pointer">
                <input id="wf-export-inputs" type="checkbox" checked={exportInputs} onChange={(event) => setExportInputs(event.target.checked)} />
                生成本次行情输入档案
              </label>
              <p className="text-xs text-muted-foreground">仅本次生成并供下载，含加载的行情和财务数据，会暂留在当前页面内存；请自行保管并遵守数据许可。原始数据最多 32 MiB，压缩包最多 16 MiB；不含代码和依赖。</p>
            </div>

            <FitTargetCheckbox
              id="wf-fit"
              checked={fitTargetToCapital}
              onChecked={setFitTargetToCapital}
              hint={FIT_TARGET_HINT}
            />

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap gap-1.5">
                {candidatePool.map((c) => {
                  const active = candidates.includes(c.id)
                  return (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => toggleCandidate(c.id)}
                      aria-pressed={active}
                      className={`px-2.5 py-1 rounded-md text-xs border transition-colors ${
                        active
                          ? 'bg-primary text-primary-foreground border-primary'
                          : 'bg-background text-muted-foreground border-border hover:bg-muted'
                      }`}
                    >
                      {c.label}
                    </button>
                  )
                })}
              </div>
              <div className="flex items-center gap-4 text-xs text-muted-foreground">
                <select
                  aria-label="滚动前推历史窗口"
                  value={period}
                  onChange={(e) => setPeriod(e.target.value as '6mo' | '1y' | '2y' | '5y')}
                  className="h-8 rounded-md border border-input bg-background px-2 text-xs text-foreground"
                >
                  <option value="6mo">近 6 个月</option>
                  <option value="1y">近 1 年</option>
                  <option value="2y">近 2 年</option>
                  <option value="5y">近 5 年</option>
                </select>
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={expanding}
                    onChange={(e) => setExpanding(e.target.checked)}
                  />
                  训练窗口逐折扩展
                </label>
              </div>
            </div>

            {error && (
              <div role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
                {error}
              </div>
            )}

            <Button type="submit" disabled={loading}>
              {loading && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              开始滚动前推检验
            </Button>
            <ElapsedNote active={loading} />
          </form>
        </CardContent>
      </Card>

      <RunPreview show={!result && !loading && !error}>
        每一折选中的候选与样本外收益、拼接起来的样本外资金曲线、各折是否一致，以及扣除多次尝试之后的夏普比率读数。
      </RunPreview>

      {notice && <p role="status" className="text-sm text-amber-700">{notice}</p>}
      {result && (
        <div key={resultKey} className="space-y-6">
          {submitted && <SubmittedConditions draft={submitted} market={result.data_meta.market} catalog={catalog} />}
          <FundamentalsMetaBanner dataMeta={result.data_meta} />
          <IndexMembershipNote membership={result.data_meta.membership} />
          <ResearchDataCoverageNote dataMeta={result.data_meta} />
          <ProviderBackoffNote backoff={result.data_meta.provider_backoff} />
          <UnpricedTailNote tail={result.data_meta.unpriced_tail_bars} />
          <RunRulesNote rules={result.rules} />
          <WalkForwardCadenceNote result={result} />
          <WalkForwardComparisonNote status={result.oos_benchmark_status} coverage={result.oos_benchmark_coverage} />
          <WalkForwardEligibilityNote folds={result.folds} catalog={catalog} />
          <WalkForwardTestCashNote folds={result.folds} />
          <WalkForwardFactorCoverage folds={result.folds} catalog={catalog} />
          <WalkForwardInputSnapshot snapshot={result.input_snapshot} dataMeta={result.data_meta} />
          <WalkForwardArchive archive={result.input_archive} reproducibility={result.input_snapshot?.reproducibility} />
          <PboNote result={result} />
          <DrawdownEpisodesTable episodes={result.oos_drawdown_episodes} />

          <MetricCardGroups
            exportNotes={[
              ...researchDataDisclosure(result.data_meta),
              { label: '样本外执行', value: '每折从空仓开始，测试首日前收盘额外生成目标，首日开盘尝试成交并计成本；未计跨折平仓及切换成本。' },
              { label: '开盘撮合限制', value: '日线的有效开盘价仅为可能成交的代理，不证明有开盘成交量或停牌状态；A 股前收与开盘近似板价，特殊板块、ST、除权和临时停牌可能不适用，缺前收时拒单。' },
              { label: '持仓与空仓限制', value: '后续信号参考上次目标而非实际成交持仓；测试期区分数据不足、主动空仓和未成交，未知原因另列。缺开盘价按目标权重推断，并非实际订单。普通组合回测仍采用原日线口径，前推改动不代表全系统无前视。' },
              ...testCashNotes(result.folds),
            ]}
            exportName="quant-walkforward-metrics.csv"
            columns="grid-cols-2 lg:grid-cols-3"
            groups={[
              ...(result.input_snapshot?.reproducibility ? [{
                title: '复现',
                cards: [
                  { label: '状态', value: result.input_snapshot.reproducibility.status === 'rerunnable_from_archive' ? '可按归档重跑（受限）' : '仅指纹，无法完整复现' },
                  { label: '代码版本', value: (result.input_snapshot.reproducibility.code.version ?? `未知（${result.input_snapshot.reproducibility.code.reason ?? '未知原因'}）`) + (result.input_snapshot.reproducibility.code.dirty ? '（含未提交修改）' : '') },
                  { label: '未保留', value: notRetainedZh(result.input_snapshot.reproducibility.not_retained) },
                ],
              }] : []),
              ...(result.oos_benchmark_coverage ? [{
                title: '基准覆盖',
                cards: [
                  { label: '日历依据', value: calendarLabel(result.oos_benchmark_coverage) },
                  { label: '测试日', value: String(result.oos_benchmark_coverage.test_days) },
                  { label: '已比较日', value: String(result.oos_benchmark_coverage.compared_days) },
                  ...result.oos_benchmark_coverage.missing.map((row) => ({
                    label: row.date,
                    value: `${benchmarkMissingZh(row.reason)}${row.previous_session ? ` · ${row.previous_session}` : ''}`,
                  })),
                ],
              }] : []),
              {
                title: 'Out-of-Sample Performance',
                cards: [
                  { label: 'OOS Return', value: fmtPct(result.oos_metrics.total_return, 2) },
                  { label: 'OOS Sharpe', value: fmtNum(result.oos_metrics.sharpe, 2) },
                  { label: 'OOS Stability', value: fmtNum(result.oos_metrics.stability, 2) },
                  tailRatioCard(result.oos_metrics.tail_ratio, 'OOS '),
                  ...tailRiskCards(result.oos_metrics, 'OOS '),
                  ...shapeCards(result.oos_metrics, 'OOS '),
                  omegaCard(result.oos_metrics.omega_ratio, 'OOS '),
                  kellyCard(result.oos_metrics.kelly_fraction, 'OOS '),
                  commonSenseCard(result.oos_metrics.common_sense_ratio, 'OOS '),
                  ...sharpeBandCard(result.oos_metrics.sharpe_band, 'OOS '),
                  ...smartSharpeCards(result.oos_metrics, 'OOS '),
                  {
                    label: 'IS → OOS Degradation',
                    value: fmtNum(result.is_vs_oos_degradation, 2),
                  },
                ],
              },
              {
                title: '搜索之后',
                cards: [
                  {
                    label: 'DSR Probability',
                    value: typeof dsrProb === 'number' ? fmtPct(dsrProb, 1) : '—',
                  },
                  {
                    label: sr0HurdleLabel(result.deflated_sharpe?.n_trials),
                    value: fmtNum(result.deflated_sharpe?.sr0_annualized, 2),
                  },
                  ...(wfe ? [{ label: wfeLabel(wfe), value: fmtPct(wfe.ratio, 1) }] : []),
                ],
              },
              {
                title: 'Out-of-Sample Drawdown',
                cards: [
                  {
                    // Read off the stitched out-of-sample equity, fold returns compounded
                    // into one path.
                    label: 'OOS Max Drawdown',
                    value: fmtPct(result.oos_metrics.max_drawdown, 2),
                  },
                  {
                    label: 'OOS Longest Underwater',
                    value:
                      result.oos_metrics.longest_underwater_bars != null
                        ? `${result.oos_metrics.longest_underwater_bars} bars`
                        : '—',
                  },
                  { label: 'OOS Ulcer Index', value: fmtPct(result.oos_metrics.ulcer_index, 2) },
                  ...monteCarloCards(result.oos_metrics.monte_carlo, 'OOS '),
                  { label: 'OOS Recovery Factor', value: fmtNum(result.oos_metrics.recovery_factor, 2) },
                  { label: 'OOS Gain-to-Pain (Monthly)', value: fmtNum(result.oos_metrics.gain_to_pain_ratio, 2) },
                ],
              },
              {
                title: 'Out-of-Sample Evidence',
                cards: [
                  { label: 'OOS Min Track Record', value: trackRecordReading(result.oos_metrics) },
                  // The probability the out-of-sample Sharpe reads above zero over its bars.
                  {
                    label: 'OOS Prob. Sharpe > 0',
                    value: fmtPct(result.oos_metrics.sharpe_above_zero_prob, 1),
                  },
                  {
                    label: 'OOS Positive 3M Windows',
                    value: rollingReading(readRollingQuarter(result.oos_metrics)),
                  },
                  {
                    label: 'OOS Positive 1Y Windows',
                    value: rollingReading(readRollingYear(result.oos_metrics)),
                  },
                  {
                    label: 'OOS Best 3M Window',
                    value: extremeReading(readRollingExtremes(result.oos_metrics, 63), 'best'),
                  },
                  {
                    label: 'OOS Worst 3M Window',
                    value: extremeReading(readRollingExtremes(result.oos_metrics, 63), 'worst'),
                  },
                  {
                    label: 'OOS Best 1Y Window',
                    value: extremeReading(readRollingExtremes(result.oos_metrics, 252), 'best'),
                  },
                  {
                    label: 'OOS Worst 1Y Window',
                    value: extremeReading(readRollingExtremes(result.oos_metrics, 252), 'worst'),
                  },
                ],
              },
              ...benchmarkGroups(result.oos_metrics, 'OOS '),
            ]}
          />

          <Card>
            <CardContent className="p-6 space-y-6">
              <EquityBenchmarkChart
                data={oosChartPoints}
                title="拼接的样本外资金曲线"
              />

              <RollingSharpeChart
                points={oosPoints}
                title="样本外滚动夏普比率"
                subject="样本外滚动夏普比率"
              />
              <RollingVolatilityChart
                points={oosPoints}
                title="样本外滚动波动率"
                subject="样本外滚动波动率"
              />
              <RollingBetaChart
                points={oosPoints}
                title="样本外滚动 beta"
                subject="样本外滚动 beta"
              />

              <OmegaCurveChart metrics={result.oos_metrics} title="样本外 Omega 曲线" />
              <WinPeriodsTable metrics={result.oos_metrics} prefix="OOS " />
              <PeriodExtremesTable metrics={result.oos_metrics} prefix="OOS " />

              <FoldConsistencyNote folds={result.folds} />

              <ScrollRegion className="overflow-x-auto rounded-lg border border-border">
                <table aria-label="样本外各折" className="w-full text-xs">
                  <thead className="bg-muted/50">
                    <tr>
                      <th scope="col" className="px-3 py-2 text-left font-medium">折</th>
                      <th scope="col" className="px-2.5 py-2 text-left font-medium">训练窗口</th>
                      <th scope="col" className="px-2.5 py-2 text-left font-medium">测试窗口</th>
                      <th scope="col" className="px-2.5 py-2 text-left font-medium">入选策略</th>
                      <th scope="col" className="px-2.5 py-2 text-right font-medium">训练夏普比率</th>
                      <th scope="col" className="px-2.5 py-2 text-right font-medium">样本外夏普比率</th>
                      <th scope="col" className="px-2.5 py-2 text-right font-medium">样本外收益</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.folds.map((f) => (
                      <tr key={f.fold} className="border-t border-border">
                        <td className="px-3 py-2 font-mono">#{f.fold}</td>
                        <td className="px-2.5 py-2 font-mono text-muted-foreground">
                          {f.train_start} → {f.train_end}
                        </td>
                        <td className="px-2.5 py-2 font-mono text-muted-foreground">
                          {f.test_start} → {f.test_end}
                        </td>
                        <td className="px-2.5 py-2">
                          {f.selected_candidate
                            ? <Badge variant="secondary">{f.selected_candidate}</Badge>
                            : <span>{f.status === 'no_rankable_candidate' ? '候选无法排名' : '无可参评候选'}</span>}
                          {f.selected_candidate && <SavePlan experimentId={result.experiment_id} candidate={f.selected_candidate} />}
                          {f.candidate_eligibility && (
                            <details className="mt-1">
                              <summary>候选资格</summary>
                              {Object.entries(f.candidate_eligibility).map(([name, info]) => (
                                <div key={name}><p>{name} · {info.ranking === 'undefined_sharpe' ? '夏普无法计算' : info.status === 'eligible' ? '可参评' : info.status} · 所需历史 {info.required_history} 根<EligibilityFailure info={info} catalog={catalog} /></p>{name !== f.selected_candidate && <SavePlan experimentId={result.experiment_id} candidate={name} />}</div>
                              ))}
                            </details>
                          )}
                        </td>
                        <td className="px-2.5 py-2 text-right font-mono">{fmtNum(f.train_sharpe, 2)}</td>
                        <td className="px-2.5 py-2 text-right font-mono">{fmtNum(f.test_sharpe, 2)}</td>
                        <td className="px-2.5 py-2 text-right font-mono">{fmtPct(f.test_return, 2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </ScrollRegion>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}
