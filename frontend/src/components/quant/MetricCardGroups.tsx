import { Card, CardContent } from '@/components/ui/card'
import { downloadMetricsCsv } from '@/lib/metric-csv'
import { metricLabelZh, metricSectionZh, metricValueZh } from '@/lib/metric-label-zh'

export type MetricCard = { label: string; value: string }

export type MetricCardGroup = { title: string; cards: MetricCard[] }

// A reading that ends with a part a phone's tile cannot hold beside the first: the day it
// fell on, as `+12.05% (2024-06-28)`, or a count beside a share, as `67.4% / 187`. That part
// goes to the next line whole instead of breaking inside itself.
function splitTrailingPart(value: string): [string, string] | null {
  const match = /^(.*\S) (\(\d{4}-\d{2}-\d{2}\)|\/ \S+)$/u.exec(value)
  return match ? [match[1], match[2]] : null
}

/**
 * Metric cards under titled groupings, the way a tearsheet's summary page
 * is sectioned: a reader looking for a drawdown reading finds it with the
 * other drawdown readings, not in one long strip of cards. A surface that
 * names a file also states the cards as a CSV download; one that names none
 * states the cards alone. Each label and title is named in Chinese on the page; the
 * `data-metric-label` attribute keeps the label as the surface stated it.
 */
export function MetricCardGroups({
  groups,
  columns,
  exportName = null,
  exportNotes = [],
}: {
  groups: MetricCardGroup[]
  columns: string
  /** The file name a surface gives its CSV; no export when left out. */
  exportName?: string | null
  exportNotes?: Array<{ label: string; value: string }>
}) {
  const exported = exportName !== null && groups.some((group) => group.cards.length > 0)
  return (
    <div className="space-y-4">
      {exported && exportName !== null && (
        <div className="flex justify-end">
          <button
            type="button"
            className="rounded-md border border-input px-3 py-1 text-xs text-muted-foreground hover:bg-accent"
            onClick={() => downloadMetricsCsv(groups, exportName, exportNotes)}
          >
            导出指标 CSV
          </button>
        </div>
      )}
      {groups.map((group) => (
        <section key={group.title} aria-label={metricSectionZh(group.title)} data-metric-section={group.title}>
          <h3 className="mb-2 text-sm font-semibold text-foreground">{metricSectionZh(group.title)}</h3>
          <div className={`grid gap-3 ${columns}`}>
            {group.cards.map((kpi) => (
              <Card key={kpi.label}>
                <CardContent className="p-4">
                  <div data-metric-label={kpi.label} className="text-xs text-muted-foreground">
                    {metricLabelZh(kpi.label)}
                  </div>
                  <div className="mt-1 text-xl font-bold font-mono text-foreground">
                    {(() => {
                      const parts = splitTrailingPart(metricValueZh(kpi.value))
                      if (!parts) return metricValueZh(kpi.value)
                      return (
                        <>
                          <span className="whitespace-nowrap">{parts[0]}</span> <span className="whitespace-nowrap text-[15px] sm:text-xl">{parts[1]}</span>
                        </>
                      )
                    })()}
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
