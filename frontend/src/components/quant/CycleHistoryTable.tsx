import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import type { PaperCycleRunRecord } from '@/lib/quant-api'
import { ScrollRegion } from '@/components/ui/scroll-region'

function formatTimestamp(ranAt: string): string {
  return ranAt.replace('T', ' ').slice(0, 19)
}

function formatDuration(durationMs: number): string {
  if (!Number.isFinite(durationMs) || durationMs < 0) return '—'
  if (durationMs < 1000) return `${Math.round(durationMs)}ms`
  return `${(durationMs / 1000).toFixed(1)}s`
}

function outcomeSummary(run: PaperCycleRunRecord): string {
  if (run.error) return `出错：${run.error}`
  const { total, rebalanced, marked, failed } = run.summary
  const parts = [`${total} 个账户`]
  if (rebalanced > 0) parts.push(`${rebalanced} 个调仓`)
  if (marked > 0) parts.push(`${marked} 个估值`)
  if (failed > 0) parts.push(`${failed} 个失败`)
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
          最近的每日循环
        </h4>
        {selectedRunId !== null && (
          <Button type="button" size="sm" variant="ghost" onClick={() => onSelect(null)}>
            回到最新一次
          </Button>
        )}
      </div>
      <ScrollRegion className="overflow-x-auto rounded-lg border border-border text-xs">
        <table className="w-full" aria-label="最近的每日循环">
          <thead className="bg-muted/50">
            <tr>
              <th scope="col" className="px-3 py-2 text-left font-medium">运行时间</th>
              <th scope="col" className="px-2.5 py-2 text-left font-medium">触发</th>
              <th scope="col" className="px-2.5 py-2 text-left font-medium">范围</th>
              <th scope="col" className="px-2.5 py-2 text-left font-medium">截至</th>
              <th scope="col" className="px-2.5 py-2 text-right font-medium">耗时</th>
              <th scope="col" className="px-2.5 py-2 text-left font-medium">结果</th>
              <th scope="col" className="px-2.5 py-2 text-right font-medium">报告</th>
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
                      {run.trigger_source === 'scheduled' ? '定时' : '手动'}
                    </Badge>
                  </td>
                  <td className="px-2.5 py-2 font-mono">
                    {run.account_filter ?? '全部账户'}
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
                      {isSelected ? '查看中' : '查看'}
                    </Button>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </ScrollRegion>
    </div>
  )
}
