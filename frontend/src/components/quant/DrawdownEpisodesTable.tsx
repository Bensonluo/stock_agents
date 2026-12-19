import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { readDrawdownEpisodes } from '@/lib/drawdown-episodes'

import { fmtPct } from './format'

const HEAD = 'px-2 py-1 text-right font-medium text-muted-foreground'
const CELL = 'px-2 py-1 text-right font-mono'

/** The deepest stretches a run spent under water, with when and how long each took. */
export function DrawdownEpisodesTable({ episodes }: { episodes: unknown }) {
  const rows = readDrawdownEpisodes(episodes)
  if (!rows) return null
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Deepest Drawdowns</CardTitle>
        <CardDescription>
          Each stretch the equity spent below a former peak, deepest first: its depth, the bars
          from the peak to the trough, and the bars to close back at the peak. An episode the run
          ended inside has not recovered.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="overflow-x-auto">
          <table aria-label="Deepest Drawdowns" className="w-full text-xs">
            <thead>
              <tr>
                <th className={HEAD}>Peak</th>
                <th className={HEAD}>Trough</th>
                <th className={HEAD}>Recovered</th>
                <th className={HEAD}>Depth</th>
                <th className={HEAD}>Bars to Trough</th>
                <th className={HEAD}>Bars to Recover</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((episode) => (
                <tr key={`${episode.peak_date}-${episode.trough_date}`}>
                  <td className={CELL}>{episode.peak_date}</td>
                  <td className={CELL}>{episode.trough_date}</td>
                  <td className={CELL}>{episode.recovery_date ?? 'not yet'}</td>
                  <td className={`${CELL} text-red-600`}>{fmtPct(episode.depth, 2)}</td>
                  <td className={CELL}>{episode.bars_to_trough}</td>
                  <td className={CELL}>{episode.bars_to_recover ?? 'not yet'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CardContent>
    </Card>
  )
}
