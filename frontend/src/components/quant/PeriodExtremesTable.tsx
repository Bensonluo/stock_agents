import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

import { metricSectionZh } from '@/lib/metric-label-zh'
import { readPeriodExtremes, type PeriodMetrics } from '@/lib/period-extremes'
import { ScrollRegion } from '@/components/ui/scroll-region'

const HEAD = 'px-2 py-1 font-medium text-muted-foreground'
const CELL = 'px-2 py-1 text-right font-mono'

// Coloured by the sign of the reading: a run that only lost states its best as a loss.
function cellClass(reading: string): string {
  return reading.startsWith('-') ? 'text-red-600' : 'text-green-700'
}

/** The best and the worst calendar period of a run, beside its benchmark's when it states one. */
export function PeriodExtremesTable({
  metrics,
  prefix = '',
}: {
  metrics: PeriodMetrics
  prefix?: string
}) {
  const rows = readPeriodExtremes(metrics)
  if (!rows) return null
  const title = metricSectionZh(`${prefix}Best / Worst Period`)
  const withBenchmark = rows.some((row) => row.benchmarkBest !== null || row.benchmarkWorst !== null)
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
        <CardDescription>
          每个完整日历周期的收益复合而成；运行开始或结束所在的周期不计入，所以运行较短时行数也少。
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ScrollRegion className="overflow-x-auto">
          <table aria-label={title} className="w-full text-xs">
            <thead>
              <tr>
                <th scope="col" className={`${HEAD} text-left`}>周期</th>
                <th scope="col" className={`${HEAD} text-right`}>策略最好</th>
                <th scope="col" className={`${HEAD} text-right`}>策略最差</th>
                {withBenchmark && (
                  <>
                    <th scope="col" className={`${HEAD} text-right`}>基准最好</th>
                    <th scope="col" className={`${HEAD} text-right`}>基准最差</th>
                  </>
                )}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.length}>
                  <td className="px-2 py-1">{row.length}</td>
                  <td className={`${CELL} ${cellClass(row.best)}`}>{row.best}</td>
                  <td className={`${CELL} ${cellClass(row.worst)}`}>{row.worst}</td>
                  {withBenchmark && (
                    <>
                      <td className={`${CELL} ${cellClass(row.benchmarkBest ?? '')}`}>
                        {row.benchmarkBest ?? '—'}
                      </td>
                      <td className={`${CELL} ${cellClass(row.benchmarkWorst ?? '')}`}>
                        {row.benchmarkWorst ?? '—'}
                      </td>
                    </>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollRegion>
      </CardContent>
    </Card>
  )
}
