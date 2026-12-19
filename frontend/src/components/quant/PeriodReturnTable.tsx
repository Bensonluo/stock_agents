import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

import { signedShade } from '@/lib/cell-shade'
import { buildPeriodReturns, PERIOD_RETURN_MONTHS } from '@/lib/period-returns'
import { fmtPct } from './format'

function cellClass(value: number | null): string {
  if (value === null) return 'text-muted-foreground'
  return value > 0 ? 'text-green-600' : value < 0 ? 'text-red-600' : ''
}

// A month or a year is shaded at full strength from these returns.
const MONTH_FULL_SHADE = 0.05
const YEAR_FULL_SHADE = 0.2

const CELL = 'px-2 py-1 text-right font-mono'

/** Calendar month and year returns of a run, the table a fund factsheet opens with. */
export function PeriodReturnTable({ points }: { points: { date: string; equity: number }[] }) {
  const table = buildPeriodReturns(points)
  if (!table) return null
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Period Returns</CardTitle>
        <CardDescription>
          Each month is its last close against the close before it, shaded by its return; a year compounds the
          months the run touched. The first and last month of a run may be partial.
          {table.droppedYears > 0 && ` ${table.droppedYears} earlier years are left out.`}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="overflow-x-auto">
          <table aria-label="Period Returns" className="w-full text-xs">
            <thead>
              <tr>
                <th className="px-2 py-1 text-left font-medium text-muted-foreground">Year</th>
                {PERIOD_RETURN_MONTHS.map((month) => (
                  <th key={month} className={`${CELL} font-medium text-muted-foreground`}>
                    {month}
                  </th>
                ))}
                <th className={`${CELL} font-medium text-muted-foreground`}>Year</th>
              </tr>
            </thead>
            <tbody>
              {table.years.map((year) => (
                <tr key={year.year}>
                  <td className="px-2 py-1 font-mono">{year.year}</td>
                  {year.months.map((value, month) => (
                    <td
                      key={month}
                      className={`${CELL} ${cellClass(value)}`}
                      style={{ backgroundColor: signedShade(value, MONTH_FULL_SHADE) }}
                    >
                      {value === null ? '—' : fmtPct(value, 2)}
                    </td>
                  ))}
                  <td
                    className={`${CELL} font-semibold ${cellClass(year.total)}`}
                    style={{ backgroundColor: signedShade(year.total, YEAR_FULL_SHADE) }}
                  >
                    {year.total === null ? '—' : fmtPct(year.total, 2)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CardContent>
      </Card>
  )
}
