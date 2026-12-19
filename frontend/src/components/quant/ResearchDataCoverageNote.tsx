import type { QuantDataMeta } from '@/lib/quant-api'

/** The loaded panel's dates and omissions, as reported by the data loader. */
export function ResearchDataCoverageNote({ dataMeta }: { dataMeta: QuantDataMeta }) {
  const loaded = dataMeta.loaded_symbols ?? []
  const failed = dataMeta.failed_symbols ?? []
  const dates = dataMeta.start && dataMeta.end
    ? `${dataMeta.start} 至 ${dataMeta.end}`
    : '未提供完整日期'
  return (
    <div role="note" aria-label="行情覆盖" className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground space-y-1">
      <div>行情面板范围：{dates} · 加载 {loaded.length} 只 · 未加载 {failed.length} 只</div>
      <div>日期是行情面板的整体范围，不代表每只股票在每一天都有数据。</div>
      {failed.length > 0 && <div>未加载：{failed.slice(0, 10).join('、')}{failed.length > 10 ? `，另有 ${failed.length - 10} 只` : ''}。这些股票未计入本次结果。</div>}
    </div>
  )
}
