'use client'

import { useState } from 'react'
import { Loader2, Repeat } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  QUANT_API,
  defaultStrategyIds,
  type QuantCatalog,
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
import { benchmarkGroups } from './benchmarkGroups'
import { DrawdownEpisodesTable } from './DrawdownEpisodesTable'
import { OmegaCurveChart } from './OmegaCurveChart'
import { PeriodExtremesTable } from './PeriodExtremesTable'
import { WinPeriodsTable } from './WinPeriodsTable'
import { MetricCardGroups } from './MetricCardGroups'
import { trackRecordReading } from '@/lib/track-record'
import { extremeReading, readRollingExtremes } from '@/lib/rolling-extremes'
import { readRollingQuarter, readRollingYear, rollingReading } from '@/lib/rolling-windows'
import { IndexMembershipNote } from './IndexMembershipNote'
import { ProviderBackoffNote } from './ProviderBackoffNote'
import { UnpricedTailNote } from './UnpricedTailNote'
import { RunRulesNote } from './RunRulesNote'
import { WalkForwardCadenceNote } from './WalkForwardCadenceNote'
import { FoldConsistencyNote } from './FoldConsistencyNote'
import { readWalkForwardEfficiency, wfeLabel } from '../../lib/walk-forward-efficiency'
import { PboNote } from './PboNote'
import { sr0HurdleLabel } from '@/lib/walkforward-readout'
import { UniverseSelect } from './UniverseSelect'
import { withOosBenchmark } from '@/lib/oos-benchmark-curve'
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
import { fmtNum, fmtPct } from './format'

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

export function WalkForwardPanel({ catalog }: { catalog: QuantCatalog }) {
  const universeIds = Object.keys(catalog.universes)
  const candidatePool = [
    ...catalog.strategies.map((s) => ({ id: s.id, label: s.name })),
    { id: 'multi_risk_parity', label: 'Multi-Strategy (Risk Parity)' },
    { id: 'multi_hrp', label: 'Multi-Strategy (HRP)' },
    { id: 'multi_fundamental_risk_parity', label: 'Multi-Strategy + Fundamental (CN PIT, RP)' },
  ]

  const [universe, setUniverse] = useState(universeIds[0] || 'us_core_leaders')
  const [period, setPeriod] = useState<'1y' | '2y' | '5y'>('2y')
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
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<WalkForwardResponse | null>(null)

  const toggleCandidate = (id: string) => {
    setCandidates((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    )
  }

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!candidates.length) {
      setError('Select at least one candidate strategy.')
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
        `At most ${MAX_WALKFORWARD_CANDIDATES} candidates may be tried in one walk-forward; this run names ${named.length}.`,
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

    setLoading(true)
    setError(null)
    try {
      const res = await QUANT_API.runWalkForward({
        universe,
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
        ...(numbers.fitMaxWeight === null ? {} : { fit_max_weight: numbers.fitMaxWeight }),
      })
      setResult(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Walk-forward validation failed')
    } finally {
      setLoading(false)
    }
  }

  const dsrProb = result?.deflated_sharpe?.dsr
  const wfe = result ? readWalkForwardEfficiency(result) : null
  // The stitched curve with the benchmark's path laid on, when the run states one
  const oosPoints = result
    ? withOosBenchmark(result.oos_equity, result.oos_benchmark_equity)
    : []

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Repeat className="h-4 w-4 text-primary" />
            Purged &amp; Embargoed Walk-Forward Validation + Deflated Sharpe Ratio
          </CardTitle>
          <CardDescription>
            Train-only strategy selection with purge/embargo isolation windows and Bailey-Lopez de Prado DSR correction for multiple-testing bias.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleRun} className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-7 gap-4">
              <div className="md:col-span-2">
                <UniverseSelect
                  id="wf-universe"
                  label="Universe"
                  value={universe}
                  onValue={setUniverse}
                  catalog={catalog}
                  showMarket
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-train">Train Bars</Label>
                <Input id="wf-train" type="number" min={SPLIT_BOUNDS.train.min} max={SPLIT_BOUNDS.train.max} value={trainBars} onChange={(e) => setTrainBars(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-test">Test Bars</Label>
                <Input id="wf-test" type="number" min={SPLIT_BOUNDS.test.min} max={SPLIT_BOUNDS.test.max} value={testBars} onChange={(e) => setTestBars(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-purge">Purge Bars</Label>
                <Input id="wf-purge" type="number" min={SPLIT_BOUNDS.purge.min} max={SPLIT_BOUNDS.purge.max} value={purgeBars} onChange={(e) => setPurgeBars(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-embargo">Embargo Bars</Label>
                <Input id="wf-embargo" type="number" min={SPLIT_BOUNDS.embargo.min} max={SPLIT_BOUNDS.embargo.max} value={embargoBars} onChange={(e) => setEmbargoBars(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-freq">Rebalance Cadence</Label>
                <select
                  id="wf-freq"
                  value={rebalanceFreq}
                  onChange={(e) =>
                    setRebalanceFreq(e.target.value as 'daily' | 'weekly' | 'biweekly' | 'monthly')
                  }
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                >
                  <option value="daily">Daily</option>
                  <option value="weekly">Weekly</option>
                  <option value="biweekly">Biweekly</option>
                  <option value="monthly">Monthly</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <div className="space-y-1.5">
                <Label htmlFor="wf-initial-cash">Initial Capital</Label>
                <Input
                  id="wf-initial-cash"
                  type="number"
                  min={CASH_FIELD.min}
                  step={CASH_FIELD.step}
                  value={initialCash}
                  onChange={(e) => setInitialCash(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-impact">Market Impact Coeff (Y)</Label>
                <Input
                  id="wf-impact"
                  type="number"
                  min={IMPACT_BOUNDS.min}
                  max={IMPACT_BOUNDS.max}
                  step={0.01}
                  value={impactCoeff}
                  onChange={(e) => setImpactCoeff(e.target.value)}
                />
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <div className="space-y-1.5">
                <Label htmlFor="wf-deadband">Turnover Deadband (0.01 = 1%)</Label>
                <Input
                  id="wf-deadband"
                  type="number"
                  min={DEADBAND_BOUNDS.min}
                  max={DEADBAND_BOUNDS.max}
                  step={DEADBAND_BOUNDS.step}
                  value={turnoverDeadband}
                  onChange={(e) => setTurnoverDeadband(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-min-trade">Minimum Trade Amount</Label>
                <Input id="wf-min-trade" type="number" min={0} step={100} value={minTrade} onChange={(e) => setMinTrade(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-cash-buffer">Cash Buffer (0.01 = 1%)</Label>
                <Input id="wf-cash-buffer" type="number" min={0} max={0.99} step={0.001} value={cashBuffer} onChange={(e) => setCashBuffer(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wf-fit-cap">Capital Fit Cap (0.25 = 25%)</Label>
                <Input
                  id="wf-fit-cap"
                  type="number"
                  min={FIT_CAP_BOUNDS.min}
                  max={FIT_CAP_BOUNDS.max}
                  step={FIT_CAP_BOUNDS.step}
                  value={fitCap}
                  onChange={(e) => setFitCap(e.target.value)}
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="wf-buffer-trials">Selection Buffers to Try (e.g. 0.25, 0.5)</Label>
              <Input
                id="wf-buffer-trials"
                type="text"
                placeholder="leave empty to try none"
                value={bufferTrials}
                onChange={(e) => setBufferTrials(e.target.value)}
              />
              <p className="text-xs text-muted-foreground">
                Each value adds one trial per selected candidate, named {`candidate@buffer=<value>`};
                a name a cross-sectional sleeve holds stays while it ranks within the band.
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
                Estimate the probability of backtest overfitting
              </label>
              <p className="text-xs text-muted-foreground">
                Runs every candidate out of sample in every fold, not only the one each fold
                selected, so the run takes longer. The reading rests on one block per fold.
              </p>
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
                  aria-label="Walk-Forward History Window"
                  value={period}
                  onChange={(e) => setPeriod(e.target.value as '1y' | '2y' | '5y')}
                  className="h-8 rounded-md border border-input bg-background px-2 text-xs text-foreground"
                >
                  <option value="1y">1Y</option>
                  <option value="2y">2Y</option>
                  <option value="5y">5Y</option>
                </select>
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={expanding}
                    onChange={(e) => setExpanding(e.target.checked)}
                  />
                  Expanding training window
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
              Run Purged Walk-Forward
            </Button>
          </form>
        </CardContent>
      </Card>

      {result && (
        <>
          <FundamentalsMetaBanner dataMeta={result.data_meta} />
          <IndexMembershipNote membership={result.data_meta.membership} />
          <ProviderBackoffNote backoff={result.data_meta.provider_backoff} />
          <UnpricedTailNote tail={result.data_meta.unpriced_tail_bars} />
          <RunRulesNote rules={result.rules} />
          <WalkForwardCadenceNote result={result} />
          <PboNote result={result} />
          <DrawdownEpisodesTable episodes={result.oos_drawdown_episodes} />

          <MetricCardGroups
            exportName="quant-walkforward-metrics.csv"
            columns="grid-cols-2 lg:grid-cols-3"
            groups={[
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
                title: 'After the Search',
                cards: [
                  {
                    label: 'Deflated Sharpe (DSR)',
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
                data={oosPoints}
                title="Stitched Strictly Out-of-Sample Equity"
              />

              <RollingSharpeChart
                points={oosPoints}
                title="OOS Rolling Sharpe"
                subject="样本外滚动夏普比率"
              />
              <RollingVolatilityChart
                points={oosPoints}
                title="OOS Rolling Volatility"
                subject="样本外滚动波动率"
              />
              <RollingBetaChart
                points={oosPoints}
                title="OOS Rolling Beta"
                subject="样本外滚动 beta"
              />

              <OmegaCurveChart metrics={result.oos_metrics} title="OOS Omega Curve" />
              <WinPeriodsTable metrics={result.oos_metrics} prefix="OOS " />
              <PeriodExtremesTable metrics={result.oos_metrics} prefix="OOS " />

              <FoldConsistencyNote folds={result.folds} />

              <div className="overflow-x-auto rounded-lg border border-border">
                <table className="w-full text-xs">
                  <thead className="bg-muted/50">
                    <tr>
                      <th className="px-3 py-2 text-left font-medium">Fold</th>
                      <th className="px-2.5 py-2 text-left font-medium">Train Window</th>
                      <th className="px-2.5 py-2 text-left font-medium">Test Window</th>
                      <th className="px-2.5 py-2 text-left font-medium">Selected</th>
                      <th className="px-2.5 py-2 text-right font-medium">Train SR</th>
                      <th className="px-2.5 py-2 text-right font-medium">Test SR</th>
                      <th className="px-2.5 py-2 text-right font-medium">Test Return</th>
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
                          <Badge variant="secondary">{f.selected_candidate}</Badge>
                        </td>
                        <td className="px-2.5 py-2 text-right font-mono">{fmtNum(f.train_sharpe, 2)}</td>
                        <td className="px-2.5 py-2 text-right font-mono">{fmtNum(f.test_sharpe, 2)}</td>
                        <td className="px-2.5 py-2 text-right font-mono">{fmtPct(f.test_return, 2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
