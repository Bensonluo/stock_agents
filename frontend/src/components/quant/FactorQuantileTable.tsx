import { useMemo, useState } from 'react'
import { keyAsName, type SleeveNamer } from '@/lib/sleeve-names'
import { buildFactorQuantiles, MAX_FACTOR_COLUMNS } from '@/lib/factor-quantiles'
import { fmtNum, fmtPct } from './format'
import { ScrollRegion } from '@/components/ui/scroll-region'

interface FactorQuantileTableProps {
  result: unknown
  nameOf?: SleeveNamer
}

/**
 * What each factor's rank buckets earned: the mean forward return of every
 * quantile and the top-minus-bottom spread with its t-statistic, the way
 * Alphalens' quantile return bar chart reads a factor. A result that states no
 * quantile return shows nothing.
 */
export function FactorQuantileTable({ result, nameOf = keyAsName }: FactorQuantileTableProps) {
  const [horizon, setHorizon] = useState('5')
  const reading = useMemo(() => buildFactorQuantiles(result, horizon), [result, horizon])
  if (!reading) return null
  const factors = reading.factors.slice(0, MAX_FACTOR_COLUMNS)
  const unlisted = reading.factors.length - factors.length
  const top = reading.quantiles.at(-1)?.label ?? ''
  const bottom = reading.quantiles[0]?.label ?? ''
  const label = `周期 ${reading.horizon}d`

  return (
    <div className="space-y-3" data-testid="factor-quantile-table">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-medium">各分位组的收益</h3>
        <label className="flex items-center gap-2 text-xs text-muted-foreground">
          分位周期
          <select
            aria-label="分位周期"
            value={reading.horizon}
            onChange={(event) => setHorizon(event.target.value)}
            className="rounded-md border border-input bg-background px-2 py-1 text-xs"
          >
            {['1', '5', '10', '20'].map((h) => (
              <option key={h} value={h}>
                {h}d
              </option>
            ))}
          </select>
        </label>
      </div>
      {unlisted > 0 && <p className="text-xs text-muted-foreground">{unlisted} 个因子未列出。</p>}
      <ScrollRegion className="overflow-x-auto rounded-lg border border-border">
        <table className="w-full text-xs" aria-label={`分位组平均远期收益 · ${label}`}>
          <thead className="bg-muted/50">
            <tr>
              <th scope="col" className="px-3 py-2 text-left font-medium">分位组</th>
              {factors.map((name) => (
                <th scope="col" key={name} className="px-2.5 py-2 text-right font-medium">
                  {nameOf(name)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {reading.quantiles.map((row) => (
              <tr key={row.label} className="border-t border-border">
                <td className="px-3 py-1.5 font-mono">{row.label}</td>
                {factors.map((name, i) => (
                  <td key={name} className="px-2.5 py-1.5 text-right font-mono">
                    {fmtPct(row.cells[i] ?? null, 2)}
                  </td>
                ))}
              </tr>
            ))}
            <tr className="border-t border-border font-medium">
              <td className="px-3 py-1.5 font-mono">
                {top} - {bottom}
              </td>
              {factors.map((name, i) => {
                const spread = reading.spread[i]
                const t = spread && spread.tStat !== null ? ` (${fmtNum(spread.tStat, 2)})` : ''
                return (
                  <td key={name} className="px-2.5 py-1.5 text-right font-mono">
                    {spread ? `${fmtPct(spread.mean, 2)}${t}` : '—'}
                  </td>
                )
              })}
            </tr>
          </tbody>
        </table>
      </ScrollRegion>
      <p className="text-xs text-muted-foreground">
        各排名组在 {reading.periods} 个区间上的平均远期收益；末行是最高一组减最低一组的差，括号里是它的 t 值。未扣交易成本。
      </p>
    </div>
  )
}
