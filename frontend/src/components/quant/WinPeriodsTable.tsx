import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

import { readWinPeriods, type WinPeriodMetrics } from '@/lib/win-periods'

const HEAD = 'px-2 py-1 font-medium text-muted-foreground'
const CELL = 'px-2 py-1 text-right font-mono'

/** How many of a run's whole calendar periods made money, beside its benchmark's when it states one. */
export function WinPeriodsTable({
  metrics,
  prefix = '',
}: {
  metrics: WinPeriodMetrics
  prefix?: string
}) {
  const rows = readWinPeriods(metrics)
  if (!rows) return null
  const withBenchmark = rows.some((row) => row.benchmarkWin !== null)
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{prefix}Winning Period</CardTitle>
        <CardDescription>
          The share of calendar periods that made money, with a period that broke even counted as
          not winning. A period the run opens or closes inside is left out.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="overflow-x-auto">
          <table aria-label={`${prefix}Winning Period`} className="w-full text-xs">
            <thead>
              <tr>
                <th className={`${HEAD} text-left`}>Period</th>
                <th className={`${HEAD} text-right`}>Run Winning</th>
                {withBenchmark && <th className={`${HEAD} text-right`}>Benchmark Winning</th>}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.length}>
                  <td className="px-2 py-1">{row.length}</td>
                  <td className={CELL}>{row.win}</td>
                  {withBenchmark && <td className={CELL}>{row.benchmarkWin ?? '—'}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CardContent>
    </Card>
  )
}
