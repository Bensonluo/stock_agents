import { useMemo, useState } from 'react'
import { buildFactorQuantiles, MAX_FACTOR_COLUMNS } from '@/lib/factor-quantiles'
import { fmtNum, fmtPct } from './format'

interface FactorQuantileTableProps {
  result: unknown
}

/**
 * What each factor's rank buckets earned: the mean forward return of every
 * quantile and the top-minus-bottom spread with its t-statistic, the way
 * Alphalens' quantile return bar chart reads a factor. A result that states no
 * quantile return shows nothing.
 */
export function FactorQuantileTable({ result }: FactorQuantileTableProps) {
  const [horizon, setHorizon] = useState('5')
  const reading = useMemo(() => buildFactorQuantiles(result, horizon), [result, horizon])
  if (!reading) return null
  const factors = reading.factors.slice(0, MAX_FACTOR_COLUMNS)
  const unlisted = reading.factors.length - factors.length
  const top = reading.quantiles.at(-1)?.label ?? ''
  const bottom = reading.quantiles[0]?.label ?? ''
  const label = `horizon ${reading.horizon}d`

  return (
    <div className="space-y-3" data-testid="factor-quantile-table">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-medium">Return by Factor Quantile</h3>
        <label className="flex items-center gap-2 text-xs text-muted-foreground">
          Quantile Horizon
          <select
            aria-label="Quantile Horizon"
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
      {unlisted > 0 && <p className="text-xs text-muted-foreground">{unlisted} more factors are not listed.</p>}
      <div className="overflow-x-auto rounded-lg border border-border">
        <table className="w-full text-xs" aria-label={`Mean Forward Return by Quantile · ${label}`}>
          <thead className="bg-muted/50">
            <tr>
              <th className="px-3 py-2 text-left font-medium">Quantile</th>
              {factors.map((name) => (
                <th key={name} className="px-2.5 py-2 text-right font-medium">
                  {name}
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
      </div>
      <p className="text-[11px] text-muted-foreground">
        The mean forward return of each rank bucket over {reading.periods} periods; the last row is the top bucket
        less the bottom one, with its t-statistic in brackets. Before costs.
      </p>
    </div>
  )
}
