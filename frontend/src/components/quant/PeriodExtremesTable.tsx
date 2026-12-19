import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

import { readPeriodExtremes, type PeriodMetrics } from '@/lib/period-extremes'

const HEAD = 'px-2 py-1 font-medium text-muted-foreground'
const CELL = 'px-2 py-1 text-right font-mono'

// Coloured by the sign of the reading: a run that only lost states its best as a loss.
function cellClass(reading: string): string {
  return reading.startsWith('-') ? 'text-red-600' : 'text-green-600'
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
  const withBenchmark = rows.some((row) => row.benchmarkBest !== null || row.benchmarkWorst !== null)
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{prefix}Best / Worst Period</CardTitle>
        <CardDescription>
          The bars of each calendar period, compounded. A period the run opens or closes inside is
          left out, so a short run states fewer rows.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="overflow-x-auto">
          <table aria-label={`${prefix}Best / Worst Period`} className="w-full text-xs">
            <thead>
              <tr>
                <th className={`${HEAD} text-left`}>Period</th>
                <th className={`${HEAD} text-right`}>Run Best</th>
                <th className={`${HEAD} text-right`}>Run Worst</th>
                {withBenchmark && (
                  <>
                    <th className={`${HEAD} text-right`}>Benchmark Best</th>
                    <th className={`${HEAD} text-right`}>Benchmark Worst</th>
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
        </div>
      </CardContent>
    </Card>
  )
}
