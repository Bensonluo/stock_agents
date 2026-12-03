import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import type { PaperCycleRunRecord } from '@/lib/quant-api'

function formatTimestamp(ranAt: string): string {
  return ranAt.replace('T', ' ').slice(0, 19)
}

function formatDuration(durationMs: number): string {
  if (!Number.isFinite(durationMs) || durationMs < 0) return '—'
  if (durationMs < 1000) return `${Math.round(durationMs)}ms`
  return `${(durationMs / 1000).toFixed(1)}s`
}

function outcomeSummary(run: PaperCycleRunRecord): string {
  if (run.error) return `Error: ${run.error}`
  const { total, rebalanced, marked, failed } = run.summary
  const parts = [`${total} acct`]
  if (rebalanced > 0) parts.push(`${rebalanced} reb`)
  if (marked > 0) parts.push(`${marked} mk`)
  if (failed > 0) parts.push(`${failed} fail`)
  return parts.join(' · ')
}

export function CycleHistoryTable({
  runs,
  selectedRunId,
  onSelect,
}: {
  runs: PaperCycleRunRecord[]
  selectedRunId: string | null
  onSelect: (runId: string | null) => void
}) {
  if (runs.length === 0) return null

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
          Recent Cycle Runs
        </h4>
        {selectedRunId !== null && (
          <Button type="button" size="sm" variant="ghost" onClick={() => onSelect(null)}>
            Back to latest
          </Button>
        )}
      </div>
      <div className="overflow-x-auto rounded-lg border border-border text-xs">
        <table className="w-full" aria-label="Recent daily cycle runs">
          <thead className="bg-muted/50">
            <tr>
              <th className="px-3 py-2 text-left font-medium">Ran at</th>
              <th className="px-2.5 py-2 text-left font-medium">Trigger</th>
              <th className="px-2.5 py-2 text-left font-medium">Scope</th>
              <th className="px-2.5 py-2 text-left font-medium">As of</th>
              <th className="px-2.5 py-2 text-right font-medium">Duration</th>
              <th className="px-2.5 py-2 text-left font-medium">Outcome</th>
              <th className="px-2.5 py-2 text-right font-medium">Report</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((run) => {
              const isSelected = selectedRunId === run.run_id
              return (
                <tr key={run.run_id} className="border-t border-border">
                  <td className="px-3 py-2 font-mono whitespace-nowrap">
                    {formatTimestamp(run.ran_at)}
                  </td>
                  <td className="px-2.5 py-2">
                    <Badge variant={run.trigger_source === 'scheduled' ? 'secondary' : 'outline'}>
                      {run.trigger_source}
                    </Badge>
                  </td>
                  <td className="px-2.5 py-2 font-mono">
                    {run.account_filter ?? 'all'}
                  </td>
                  <td className="px-2.5 py-2 font-mono whitespace-nowrap">
                    {run.as_of ?? '—'}
                  </td>
                  <td className="px-2.5 py-2 text-right font-mono whitespace-nowrap">
                    {formatDuration(run.duration_ms)}
                  </td>
                  <td
                    className={`px-2.5 py-2 ${run.error || run.summary.failed > 0 ? 'text-destructive' : 'text-muted-foreground'}`}
                  >
                    {outcomeSummary(run)}
                  </td>
                  <td className="px-2.5 py-2 text-right">
                    <Button
                      type="button"
                      size="sm"
                      variant={isSelected ? 'secondary' : 'outline'}
                      aria-pressed={isSelected}
                      onClick={() => onSelect(isSelected ? null : run.run_id)}
                    >
                      {isSelected ? 'Viewing' : 'Inspect'}
                    </Button>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
