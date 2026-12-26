import { useMemo, useState } from 'react'
import { keyAsName, type SleeveNamer } from '@/lib/sleeve-names'
import { buildIcCalendar, cellShade } from '@/lib/factor-ic-calendar'
import { fmtNum } from './format'
import { ScrollRegion } from '@/components/ui/scroll-region'

const MAX_COLUMNS = 12

function yearCell(cell: { icMean: number | null; tStatNw: number | null } | undefined): string {
  if (!cell || cell.icMean === null) return '—'
  const t = cell.tStatNw === null ? '' : ' (' + fmtNum(cell.tStatNw, 2) + ')'
  return fmtNum(cell.icMean, 4) + t
}

interface FactorIcCalendarProps {
  result: unknown
  nameOf?: SleeveNamer
}

/**
 * When each factor's rank IC was made: the monthly IC of every factor as one
 * shaded grid, the way Alphalens' monthly IC heatmap reads a factor, and the
 * yearly IC beside it with its Newey-West t-statistic. A result that states no
 * calendar shows nothing.
 */
export function FactorIcCalendar({ result, nameOf = keyAsName }: FactorIcCalendarProps) {
  const [horizon, setHorizon] = useState('5')
  const reading = useMemo(() => buildIcCalendar(result, horizon), [result, horizon])
  if (!reading) return null
  const factors = reading.factors.slice(0, MAX_COLUMNS)
  const unlisted = reading.factors.length - factors.length
  const label = `${reading.horizon}d`

  return (
    <div className="space-y-3" data-testid="factor-ic-calendar">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-medium">按月与按年的 Rank IC</h3>
        <label className="flex items-center gap-2 text-xs text-muted-foreground">
          IC 周期
          <select
            aria-label="IC 周期"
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
        <table className="w-full text-xs" aria-label={`按月的 Rank IC · 周期 ${label}`}>
          <thead className="bg-muted/50">
            <tr>
              <th scope="col" className="px-3 py-2 text-left font-medium">月份</th>
              {factors.map((name) => (
                <th scope="col" key={name} className="px-2.5 py-2 text-right font-medium">
                  {nameOf(name)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {reading.months.map((row) => (
              <tr key={row.period} className="border-t border-border">
                <td className="px-3 py-1.5 font-mono">{row.period}</td>
                {factors.map((name, i) => (
                  <td
                    key={name}
                    className="px-2.5 py-1.5 text-right font-mono"
                    style={{ backgroundColor: cellShade(row.cells[i] ?? null) }}
                  >
                    {row.cells[i] === null || row.cells[i] === undefined ? '—' : fmtNum(row.cells[i], 4)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollRegion>
      <ScrollRegion className="overflow-x-auto rounded-lg border border-border">
        <table className="w-full text-xs" aria-label={`按年的 Rank IC · 周期 ${label}`}>
          <thead className="bg-muted/50">
            <tr>
              <th scope="col" className="px-3 py-2 text-left font-medium">年份</th>
              {factors.map((name) => (
                <th scope="col" key={name} className="px-2.5 py-2 text-right font-medium">
                  {nameOf(name)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {reading.years.map((row) => (
              <tr key={row.period} className="border-t border-border">
                <td className="px-3 py-1.5 font-mono">{row.period}</td>
                {factors.map((name, i) => {
                  const cell = row.cells[i]
                  return (
                    <td key={name} className="px-2.5 py-1.5 text-right font-mono">
                      {yearCell(cell)}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollRegion>
      <p className="text-xs text-muted-foreground">
        按年的表给出当年的平均 Rank IC，括号里是它的 Newey-West t 值；按月的表给出当月的平均 Rank IC。
      </p>
    </div>
  )
}
