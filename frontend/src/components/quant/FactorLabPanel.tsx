'use client'

import { SavePlan } from '@/components/plans/SavePlan'
import { useResearchRun } from './ResearchDraft'

import { useState } from 'react'
import { Loader2, SlidersHorizontal } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { RunPreview } from './RunPreview'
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
import { FundamentalsMetaBanner } from './FundamentalsMetaBanner'
import { IndexMembershipNote } from './IndexMembershipNote'
import { ResearchDataCoverageNote } from './ResearchDataCoverageNote'
import { UnpricedTailNote } from './UnpricedTailNote'
import { ProviderBackoffNote } from './ProviderBackoffNote'
import { MultipleTestingNote } from './MultipleTestingNote'
import { FactorWindowNote } from './FactorWindowNote'
import { FactorIcCalendar } from './FactorIcCalendar'
import { FactorQuantileTable } from './FactorQuantileTable'
import { SectorNeutralizationNote } from './SectorNeutralizationNote'
import { UniverseSelect } from './UniverseSelect'
import { fmtNum, fmtPct, parseSymbols } from './format'
import { ScrollRegion } from '@/components/ui/scroll-region'
import { ChosenDescriptions } from './ChosenDescriptions'

export function FactorLabPanel({ catalog }: { catalog: QuantCatalog }) {
  // A factor the catalog names in Chinese reads so in the result; one it does not keeps its key.
  const nameOf = (key: string): string =>
    catalog.factors.find((f) => f.name === key)?.name_zh ?? key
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
  const chosenFactors = catalog.factors.filter((f) => selectedFactors.includes(f.name))
  const [nQuantiles, setNQuantiles] = useState('4')
  const [neutralizeSectors, setNeutralizeSectors] = useState(true)
  const { run, loading, error, setError, result, notice, resultKey } = useResearchRun<FactorEvalResponse>(
    'factors',
    { universe, customSymbols, period },
    (from) => {
      setUniverse(from.universe)
      setCustomSymbols(from.customSymbols)
      setPeriod(from.period)
    },
    [selectedFactors, nQuantiles, neutralizeSectors],
  )

  const toggleFactor = (name: string) => {
    setSelectedFactors((prev) =>
      prev.includes(name) ? prev.filter((item) => item !== name) : [...prev, name]
    )
  }

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedFactors.length) {
      setError('请至少选择一个因子。')
      return
    }
    const q = Number.parseInt(nQuantiles, 10)
    if (!Number.isFinite(q) || q < 2 || q > 10) {
      setError('分位组数需为 2 到 10 之间的整数。')
      return
    }
    const parsedSymbols = parseSymbols(customSymbols)
    if (parsedSymbols.length > MAX_CUSTOM_SYMBOLS) {
      setError(`自定义代码最多 ${MAX_CUSTOM_SYMBOLS} 个。`)
      return
    }

    await run(() => QUANT_API.evaluateFactors({
      ...(parsedSymbols.length ? { symbols: parsedSymbols } : { universe }),
      period,
      factors: selectedFactors,
      horizons: [5, 10, 20],
      n_quantiles: q,
      neutralize_sectors: neutralizeSectors,
    }), '因子检验失败')
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <SlidersHorizontal className="h-4 w-4 text-primary" />
            因子检验
          </CardTitle>
          <CardDescription>
            在股票池上逐个检验因子：用下一根开盘价的远期收益读 Rank IC 与分位收益，看它在不同持有期、不同年份是否稳定，以及因子之间是否重复。做法参照 Alphalens。
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleRun} className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <UniverseSelect
                id="fl-universe"
                label="股票池"
                value={universe}
                onValue={setUniverse}
                catalog={catalog}
                showMarket
              />
              <div className="space-y-1.5">
                <Label htmlFor="fl-symbols">自定义代码(选填)</Label>
                <Input
                  id="fl-symbols"
                  placeholder="AAPL, MSFT, NVDA, JPM..."
                  value={customSymbols}
                  onChange={(e) => setCustomSymbols(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="fl-period">历史窗口</Label>
                <select
                  id="fl-period"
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
                <Label htmlFor="fl-quantiles">分位组数</Label>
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
                  因子({selectedFactors.length} 个选中)
                </span>
                <label className="flex items-center gap-2 text-xs text-muted-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={neutralizeSectors}
                    onChange={(e) => setNeutralizeSectors(e.target.checked)}
                  />
                  做行业中性化
                </label>
              </div>
              <div className="space-y-1.5">
                {fundamentalFactors.length > 0 && (
                  <div className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
                    量价因子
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
                        title={f.description_zh ?? f.description}
                        aria-pressed={active}
                        className={`px-2.5 py-1 rounded-md text-xs border transition-colors ${
                          active
                            ? 'bg-primary text-primary-foreground border-primary'
                            : 'bg-background text-muted-foreground border-border hover:bg-muted'
                        }`}
                      >
                        {f.name_zh ?? f.name}
                      </button>
                    )
                  })}
                </div>
              </div>
              {fundamentalFactors.length > 0 && (
                <div className="space-y-1.5">
                  <div className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
                    基本面(A 股时点数据)
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {fundamentalFactors.map((f) => {
                      const active = selectedFactors.includes(f.name)
                      return (
                        <button
                          key={f.name}
                          type="button"
                          onClick={() => toggleFactor(f.name)}
                          title={f.description_zh ?? f.description}
                          aria-pressed={active}
                          className={`px-2.5 py-1 rounded-md text-xs border transition-colors ${
                            active
                              ? 'bg-primary text-primary-foreground border-primary'
                              : 'bg-background text-muted-foreground border-border hover:bg-muted'
                          }`}
                        >
                          {f.name_zh ?? f.name}
                        </button>
                      )
                    })}
                  </div>
                </div>
              )}
            </div>

            {/* A button's hover text is out of reach on a phone, so each chosen factor states its
             * description again in a list under the buttons. */}
            <ChosenDescriptions
              label="已选因子的说明"
              items={chosenFactors.map((f) => ({ key: f.name, name: f.name_zh ?? f.name, description: f.description_zh ?? f.description }))}
            />

            {error && (
              <div role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
                {error}
              </div>
            )}

            <Button type="submit" disabled={loading}>
              {loading && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              开始检验
            </Button>
          </form>
        </CardContent>
      </Card>

      <RunPreview show={!result && !loading && !error}>
        每个因子的 Rank IC、分位组收益与按月按年的 IC，因子之间的相关，以及把所有检验放在一起看的多重检验读数。
      </RunPreview>

      {notice && <p role="status" className="text-sm text-amber-700">{notice}</p>}
      {result && (
        <Card key={resultKey}>
          {Object.keys(result.tearsheets ?? {}).map((factor) => {
            const experiment = result.experiment_id
            return experiment && <div key={factor} className="flex flex-wrap items-center gap-2 px-5 pt-3 text-sm">
              {nameOf(factor)} <SavePlan experimentId={experiment} candidate={factor} factor />
            </div>
          })}
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle className="text-base">因子报告(按下一根开盘价成交)</CardTitle>
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <Badge variant="secondary">{result.data_meta.loaded_symbols.length} 只股票</Badge>
                <Badge variant="outline">{result.data_meta.bars} 根 bar</Badge>
                <Badge variant="outline">{result.data_meta.market.toUpperCase()}</Badge>
              </div>
            </div>
          </CardHeader>
          <CardContent className="space-y-6">
            <FundamentalsMetaBanner dataMeta={result.data_meta} />
            <IndexMembershipNote membership={result.data_meta.membership} />
            <ResearchDataCoverageNote dataMeta={result.data_meta} />
            <ProviderBackoffNote backoff={result.data_meta.provider_backoff} />
            <UnpricedTailNote tail={result.data_meta.unpriced_tail_bars} />
            <SectorNeutralizationNote summary={result.sector_neutralization} />
            <FactorWindowNote result={result} nameOf={nameOf} />
            <MultipleTestingNote result={result} />

            <FactorQuantileTable result={result} nameOf={nameOf} />
            <FactorIcCalendar result={result} nameOf={nameOf} />

            <ScrollRegion className="overflow-x-auto rounded-lg border border-border">
              <table className="w-full text-xs">
                <thead className="bg-muted/50">
                  <tr>
                    <th scope="col" className="px-3 py-2 text-left font-medium">因子</th>
                    <th scope="col" className="px-2.5 py-2 text-right font-medium">覆盖率</th>
                    <th scope="col" className="px-2.5 py-2 text-right font-medium">周期</th>
                    <th scope="col" className="px-2.5 py-2 text-right font-medium">Rank IC</th>
                    <th scope="col" className="px-2.5 py-2 text-right font-medium">ICIR</th>
                    <th scope="col" className="px-2.5 py-2 text-right font-medium">NW t 值</th>
                    <th scope="col" className="px-2.5 py-2 text-right font-medium">命中率</th>
                    <th scope="col" className="px-2.5 py-2 text-right font-medium">多空价差</th>
                    <th scope="col" className="px-2.5 py-2 text-right font-medium">单调性</th>
                    <th scope="col" className="px-2.5 py-2 text-right font-medium">1 日自相关</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.values(result.tearsheets).flatMap((ts) =>
                    Object.entries(ts.horizons).map(([h, metrics]) => (
                      <tr key={`${ts.factor_name}-${h}`} className="border-t border-border">
                        <td className="px-3 py-2 font-medium text-foreground">{nameOf(ts.factor_name)}</td>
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
            </ScrollRegion>

            <CorrelationMatrixTable
              matrix={result.correlation_matrix}
              title="因子间 Spearman 相关(冗余)"
              nameOf={nameOf}
              cornerLabel="因子"
            />
          </CardContent>
        </Card>
      )}
    </div>
  )
}
