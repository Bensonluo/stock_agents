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
import { DEADBAND_BOUNDS, readOrderRuleFields } from '@/lib/run-rules'
import { FIT_TARGET_HINT, FitTargetCheckbox } from './FitTargetCheckbox'
import { FundamentalsMetaBanner } from './FundamentalsMetaBanner'
import { IndexMembershipNote } from './IndexMembershipNote'
import { ProviderBackoffNote } from './ProviderBackoffNote'
import { RunRulesNote } from './RunRulesNote'
import { UniverseSelect } from './UniverseSelect'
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
  const [trainBars, setTrainBars] = useState('160')
  const [testBars, setTestBars] = useState('50')
  const [purgeBars, setPurgeBars] = useState('5')
  const [embargoBars, setEmbargoBars] = useState('5')
  const [expanding, setExpanding] = useState(false)
  // The three order rules a paper account trades under; 0 leaves a walk-forward without them.
  // The deadband starts at 0 because a walk-forward that names none gets the run it had.
  const [turnoverDeadband, setTurnoverDeadband] = useState('0')
  const [minTrade, setMinTrade] = useState('0')
  const [cashBuffer, setCashBuffer] = useState('0')
  const [fitTargetToCapital, setFitTargetToCapital] = useState(false)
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
    const orderRules = readOrderRuleFields({ turnoverDeadband, minTrade, cashBuffer })
    if (typeof orderRules === 'string') {
      setError(orderRules)
      return
    }

    setLoading(true)
    setError(null)
    try {
      const res = await QUANT_API.runWalkForward({
        universe,
        period,
        candidates,
        train_bars: train,
        test_bars: test,
        purge_bars: purge,
        embargo_bars: embargo,
        expanding,
        rebalance_freq: 'monthly',
        turnover_deadband: orderRules.turnoverDeadband,
        min_trade_notional: orderRules.minTrade,
        cash_buffer_pct: orderRules.cashBuffer,
        fit_target_to_capital: fitTargetToCapital,
      })
      setResult(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Walk-forward validation failed')
    } finally {
      setLoading(false)
    }
  }

  const dsrProb = result?.deflated_sharpe?.dsr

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
            <div className="grid grid-cols-1 md:grid-cols-6 gap-4">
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
          <RunRulesNote rules={result.rules} />
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
            {[
              { label: 'OOS Return', value: fmtPct(result.oos_metrics.total_return, 2) },
              { label: 'OOS Sharpe', value: fmtNum(result.oos_metrics.sharpe, 2) },
              {
                label: 'Deflated Sharpe (DSR)',
                value: typeof dsrProb === 'number' ? fmtPct(dsrProb, 1) : '—',
              },
              {
                label: 'SR0 Hurdle (N trials)',
                value: fmtNum(result.deflated_sharpe?.sr0_annualized, 2),
              },
              {
                label: 'IS → OOS Degradation',
                value: fmtNum(result.is_vs_oos_degradation, 2),
              },
            ].map((kpi) => (
              <Card key={kpi.label}>
                <CardContent className="p-4">
                  <div className="text-xs text-muted-foreground">{kpi.label}</div>
                  <div className="mt-1 text-xl font-bold font-mono text-foreground">{kpi.value}</div>
                </CardContent>
              </Card>
            ))}
          </div>

          <Card>
            <CardContent className="p-6 space-y-6">
              <EquityBenchmarkChart
                data={result.oos_equity}
                title="Stitched Strictly Out-of-Sample Equity"
              />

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
