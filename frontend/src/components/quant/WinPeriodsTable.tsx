import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

import { metricSectionZh } from '@/lib/metric-label-zh'
import { readWinPeriods, type WinPeriodMetrics } from '@/lib/win-periods'
import { ScrollRegion } from '@/components/ui/scroll-region'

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
  const title = metricSectionZh(`${prefix}Winning Period`)
  const withBenchmark = rows.some((row) => row.benchmarkWin !== null)
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
        <CardDescription>
          完整日历周期里赚钱的占比；打平的周期计为未赚钱，运行开始或结束所在的周期不计入。
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ScrollRegion className="overflow-x-auto">
          <table aria-label={title} className="w-full text-xs">
            <thead>
              <tr>
                <th scope="col" className={`${HEAD} text-left`}>周期</th>
                <th scope="col" className={`${HEAD} text-right`}>策略赚钱占比</th>
                {withBenchmark && <th scope="col" className={`${HEAD} text-right`}>基准赚钱占比</th>}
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
        </ScrollRegion>
      </CardContent>
    </Card>
  )
}
