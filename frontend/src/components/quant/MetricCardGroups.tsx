import { Card, CardContent } from '@/components/ui/card'

export type MetricCard = { label: string; value: string }

export type MetricCardGroup = { title: string; cards: MetricCard[] }

/**
 * Metric cards under titled groupings, the way a tearsheet's summary page
 * is sectioned: a reader looking for a drawdown reading finds it with the
 * other drawdown readings, not in one long strip of cards.
 */
export function MetricCardGroups({
  groups,
  columns,
}: {
  groups: MetricCardGroup[]
  columns: string
}) {
  return (
    <div className="space-y-4">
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
