import { Card, CardContent } from '@/components/ui/card'
import { downloadMetricsCsv } from '@/lib/metric-csv'

export type MetricCard = { label: string; value: string }

export type MetricCardGroup = { title: string; cards: MetricCard[] }

/**
 * Metric cards under titled groupings, the way a tearsheet's summary page
 * is sectioned: a reader looking for a drawdown reading finds it with the
 * other drawdown readings, not in one long strip of cards. A surface that
 * names a file also states the cards as a CSV download; one that names none
 * states the cards alone.
 */
export function MetricCardGroups({
  groups,
  columns,
  exportName = null,
}: {
  groups: MetricCardGroup[]
  columns: string
  /** The file name a surface gives its CSV; no export when left out. */
  exportName?: string | null
}) {
  const exported = exportName !== null && groups.some((group) => group.cards.length > 0)
  return (
    <div className="space-y-4">
      {exported && exportName !== null && (
        <div className="flex justify-end">
          <button
            type="button"
            className="rounded-md border border-input px-3 py-1 text-xs text-muted-foreground hover:bg-accent"
            onClick={() => downloadMetricsCsv(groups, exportName)}
          >
            导出指标 CSV
          </button>
        </div>
      )}
      {groups.map((group) => (
        <section key={group.title} aria-label={group.title}>
          <h3 className="mb-2 text-sm font-semibold text-foreground">{group.title}</h3>
          <div className={`grid gap-3 ${columns}`}>
            {group.cards.map((kpi) => (
              <Card key={kpi.label}>
                <CardContent className="p-4">
                  <div data-metric-label className="text-xs text-muted-foreground">
                    {kpi.label}
                  </div>
                  <div className="mt-1 text-xl font-bold font-mono text-foreground">
                    {kpi.value}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        </section>
      ))}
    </div>
  )
}
