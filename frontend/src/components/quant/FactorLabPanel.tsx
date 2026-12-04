'use client'

import { useState } from 'react'
import { Loader2, SlidersHorizontal } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Badge } from '@/components/ui/badge'
import {
  MAX_CUSTOM_SYMBOLS,
  QUANT_API,
  type FactorEvalResponse,
  type QuantCatalog,
} from '@/lib/quant-api'
import { CorrelationMatrixTable } from './QuantCharts'
import { fmtNum, fmtPct, parseSymbols } from './format'

export function FactorLabPanel({ catalog }: { catalog: QuantCatalog }) {
  const universeIds = Object.keys(catalog.universes)
  const [universe, setUniverse] = useState(universeIds[0] || 'us_core_leaders')
  const [customSymbols, setCustomSymbols] = useState('')
  const [period, setPeriod] = useState<'6mo' | '1y' | '2y' | '5y'>('2y')
  const priceVolumeFactors = catalog.factors.filter((f) => !f.requires_fundamentals)
  const fundamentalFactors = catalog.factors.filter((f) => f.requires_fundamentals)
  const [selectedFactors, setSelectedFactors] = useState<string[]>(
    (priceVolumeFactors.length ? priceVolumeFactors : catalog.factors)
      .slice(0, 5)
      .map((f) => f.name)
  )
  const [nQuantiles, setNQuantiles] = useState('4')
  const [neutralizeSectors, setNeutralizeSectors] = useState(true)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<FactorEvalResponse | null>(null)

  const toggleFactor = (name: string) => {
    setSelectedFactors((prev) =>
      prev.includes(name) ? prev.filter((item) => item !== name) : [...prev, name]
    )
  }

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedFactors.length) {
      setError('Select at least one factor to evaluate.')
      return
    }
    const q = Number.parseInt(nQuantiles, 10)
    if (!Number.isFinite(q) || q < 2 || q > 10) {
      setError('Quantiles must be an integer between 2 and 10.')
      return
    }
    const parsedSymbols = parseSymbols(customSymbols)
    if (parsedSymbols.length > MAX_CUSTOM_SYMBOLS) {
      setError(`Custom symbol lists are capped at ${MAX_CUSTOM_SYMBOLS} tickers.`)
      return
    }

    setLoading(true)
    setError(null)
    try {
      const res = await QUANT_API.evaluateFactors({
        ...(parsedSymbols.length ? { symbols: parsedSymbols } : { universe }),
        period,
        factors: selectedFactors,
        horizons: [5, 10, 20],
        n_quantiles: q,
        neutralize_sectors: neutralizeSectors,
      })
      setResult(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Factor evaluation failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <SlidersHorizontal className="h-4 w-4 text-primary" />
            Alphalens-Style Multi-Horizon Factor Research Lab
          </CardTitle>
          <CardDescription>
            Zero-lookahead next-open forward returns, Newey-West HAC t-statistics, quantile monotonicity, and cross-factor redundancy.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleRun} className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <div className="space-y-1.5">
                <Label htmlFor="fl-universe">Preset Universe</Label>
                <select
                  id="fl-universe"
                  value={universe}
                  onChange={(e) => setUniverse(e.target.value)}
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                >
                  {Object.values(catalog.universes).map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} ({u.market.toUpperCase()})
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="fl-symbols">Custom Symbols (optional)</Label>
                <Input
                  id="fl-symbols"
                  placeholder="AAPL, MSFT, NVDA, JPM..."
                  value={customSymbols}
                  onChange={(e) => setCustomSymbols(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="fl-period">History Window</Label>
                <select
                  id="fl-period"
                  value={period}
                  onChange={(e) => setPeriod(e.target.value as '6mo' | '1y' | '2y' | '5y')}
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                >
                  <option value="1y">1 Year</option>
                  <option value="2y">2 Years</option>
                  <option value="5y">5 Years</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="fl-quantiles">Quantile Buckets</Label>
                <Input
                  id="fl-quantiles"
                  type="number"
                  min={2}
                  max={10}
                  value={nQuantiles}
                  onChange={(e) => setNQuantiles(e.target.value)}
                />
              </div>
            </div>

            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-sm font-medium leading-none">
                  Factors ({selectedFactors.length} selected)
                </span>
                <label className="flex items-center gap-2 text-xs text-muted-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={neutralizeSectors}
                    onChange={(e) => setNeutralizeSectors(e.target.checked)}
                  />
                  Sector-neutralize (OLS residuals)
                </label>
              </div>
              <div className="space-y-1.5">
                {fundamentalFactors.length > 0 && (
                  <div className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
                    Price &amp; Volume
                  </div>
                )}
                <div className="flex flex-wrap gap-1.5">
                  {priceVolumeFactors.map((f) => {
                    const active = selectedFactors.includes(f.name)
                    return (
                      <button
                        key={f.name}
                        type="button"
                        onClick={() => toggleFactor(f.name)}
                        title={f.description}
                        aria-pressed={active}
                        className={`px-2.5 py-1 rounded-md text-xs border transition-colors ${
                          active
                            ? 'bg-primary text-primary-foreground border-primary'
                            : 'bg-background text-muted-foreground border-border hover:bg-muted'
                        }`}
                      >
                        {f.name}
                      </button>
                    )
                  })}
                </div>
              </div>
              {fundamentalFactors.length > 0 && (
                <div className="space-y-1.5">
                  <div className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
                    Fundamentals (CN Point-in-Time)
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {fundamentalFactors.map((f) => {
                      const active = selectedFactors.includes(f.name)
                      return (
                        <button
                          key={f.name}
                          type="button"
                          onClick={() => toggleFactor(f.name)}
                          title={f.description}
                          aria-pressed={active}
                          className={`px-2.5 py-1 rounded-md text-xs border transition-colors ${
                            active
                              ? 'bg-primary text-primary-foreground border-primary'
                              : 'bg-background text-muted-foreground border-border hover:bg-muted'
                          }`}
                        >
                          {f.name}
                        </button>
                      )
                    })}
                  </div>
                </div>
              )}
            </div>

            {error && (
              <div role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
                {error}
              </div>
            )}

            <Button type="submit" disabled={loading}>
              {loading && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              Evaluate Factors
            </Button>
          </form>
        </CardContent>
      </Card>

      {result && (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle className="text-base">Factor Tearsheets (Next-Open Execution)</CardTitle>
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <Badge variant="secondary">{result.data_meta.loaded_symbols.length} symbols</Badge>
                <Badge variant="outline">{result.data_meta.bars} bars</Badge>
                <Badge variant="outline">{result.data_meta.market.toUpperCase()}</Badge>
              </div>
            </div>
          </CardHeader>
          <CardContent className="space-y-6">
            {result.data_meta.fundamentals?.enabled && (
              <div
                role="status"
                className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1"
              >
                <div className="font-medium text-foreground">
                  CN Point-in-Time Fundamentals · PIT lag: notice_date +{' '}
                  {result.data_meta.fundamentals.pit_lag_days}d · Filings:{' '}
                  {result.data_meta.fundamentals.loaded_symbols.length}/
                  {result.data_meta.loaded_symbols.length} · Market caps:{' '}
                  {result.data_meta.fundamentals.market_caps_symbols.length}/
                  {result.data_meta.loaded_symbols.length}
                </div>
                <div>{result.data_meta.fundamentals.restatement_caveat}</div>
              </div>
            )}

            <div className="overflow-x-auto rounded-lg border border-border">
              <table className="w-full text-xs">
                <thead className="bg-muted/50">
                  <tr>
                    <th className="px-3 py-2 text-left font-medium">Factor</th>
                    <th className="px-2.5 py-2 text-right font-medium">Coverage</th>
                    <th className="px-2.5 py-2 text-right font-medium">Horizon</th>
                    <th className="px-2.5 py-2 text-right font-medium">Rank IC</th>
                    <th className="px-2.5 py-2 text-right font-medium">ICIR</th>
                    <th className="px-2.5 py-2 text-right font-medium">NW t-stat</th>
                    <th className="px-2.5 py-2 text-right font-medium">Hit Rate</th>
                    <th className="px-2.5 py-2 text-right font-medium">Top-Bottom</th>
                    <th className="px-2.5 py-2 text-right font-medium">Monotonicity</th>
                    <th className="px-2.5 py-2 text-right font-medium">1d Autocorr</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.values(result.tearsheets).flatMap((ts) =>
                    Object.entries(ts.horizons).map(([h, metrics]) => (
                      <tr key={`${ts.factor_name}-${h}`} className="border-t border-border">
                        <td className="px-3 py-2 font-medium text-foreground">{ts.factor_name}</td>
                        <td className="px-2.5 py-2 text-right font-mono">{fmtPct(ts.mean_coverage, 1)}</td>
                        <td className="px-2.5 py-2 text-right font-mono">{h}d</td>
                        <td className="px-2.5 py-2 text-right font-mono">{fmtNum(metrics.ic?.ic_mean, 4)}</td>
                        <td className="px-2.5 py-2 text-right font-mono">{fmtNum(metrics.ic?.icir, 2)}</td>
                        <td className="px-2.5 py-2 text-right font-mono">{fmtNum(metrics.ic?.t_stat_nw, 2)}</td>
                        <td className="px-2.5 py-2 text-right font-mono">{fmtPct(metrics.ic?.ic_positive_rate, 1)}</td>
                        <td className="px-2.5 py-2 text-right font-mono">{fmtPct(metrics.quantiles.long_short_mean, 2)}</td>
                        <td className="px-2.5 py-2 text-right font-mono">{fmtNum(metrics.quantiles.monotonicity, 2)}</td>
                        <td className="px-2.5 py-2 text-right font-mono">{fmtNum(ts.turnover.rank_autocorr_1d, 2)}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            <CorrelationMatrixTable
              matrix={result.correlation_matrix}
              title="Cross-Factor Spearman Redundancy Matrix"
            />
          </CardContent>
        </Card>
      )}
    </div>
  )
}
