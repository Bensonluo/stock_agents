'use client'

import { useEffect, useState } from 'react'
import { RotateCcw } from 'lucide-react'
import { Notice } from '@/components/ui/notice'
import { Button } from '@/components/ui/button'
import { fetchTraces, type RunTraceRecord } from '@/lib/trace-api'
import { DeviationTable } from './DeviationsView'
import { loadErrorZh } from '@/lib/api-error'

// The runs listed before the rest is folded away; a day's trace reads to thousands of pixels otherwise.
const TRACES_SHOWN = 20

type StageValue = string | null | Record<string, string> | unknown[]

const STAGES: [string, (trace: RunTraceRecord) => StageValue][] = [
  ['信号截止', (t) => t.data_cutoff ?? '未记录'],
  ['目标', (t) => t.target],
  ['约束后目标', (t) => t.constrained_target],
  ['拟下订单', (t) => t.intended_orders],
  ['拒绝', (t) => t.rejects],
  ['模拟成交', (t) => t.fills],
  ['收盘估值', (t) => t.close_marks],
  ['手动干预', (t) => t.manual_interventions],
]

/** How many entries a stage holds, in a reader's words; a stage with none says so. */
const countReading = (value: unknown): string | null => {
  if (Array.isArray(value)) return value.length === 0 ? '无' : `${value.length} 项`
  if (typeof value === 'object' && value !== null) {
    const size = Object.keys(value).length
    return size === 0 ? '无' : `${size} 项`
  }
  return null
}

function Stage({ label, value }: { label: string; value: StageValue }) {
  if (typeof value !== 'object') return <li>{label}：{value}</li>
  return (
    <li>
      <details>
        <summary className="cursor-pointer">{label}：{countReading(value)}</summary>
        <pre className="whitespace-pre-wrap break-words overflow-x-auto max-w-full mt-2 text-xs">
          {JSON.stringify(value, null, 2)}
        </pre>
      </details>
    </li>
  )
}

export function TraceTimeline({ traces }: { traces: RunTraceRecord[] }) {
  const [showAll, setShowAll] = useState(false)
  const shown = showAll ? traces : traces.slice(0, TRACES_SHOWN)
  const rest = traces.length - shown.length
  return <section aria-label="运行追溯" className="rounded-lg border bg-card p-5 text-sm"><h3 className="mb-3 text-base font-semibold">运行追溯</h3>
    {traces.length === 0 && <p>暂无运行记录</p>}
    {shown.map((trace) => (
      // One line says which run it is; the eight stages open on request.
      <details key={`${trace.cycle_date}-${trace.kind}`} className="mb-2 rounded-md border bg-background p-3">
        <summary className="cursor-pointer font-medium">
          {trace.plan_version && `V${trace.plan_version} · `}{trace.cycle_date} · {trace.kind === 'manual' ? '手动调仓' : '自动运行'} · 重跑 {trace.rerun_count} 次
        </summary>
        {trace.status === 'paused' && <p>仍按收盘估值；允许手动调仓，不允许自动调仓</p>}
        {trace.time_precision === 'date_only' && <p>行情仅提供日期，未提供开盘与收盘的具体时间。</p>}
        {trace.status === 'incomplete' && <p>待排查：运行记录未完整写入。</p>}
        {!!trace.explanations?.length && <div className="my-3">
          <DeviationTable rows={trace.explanations.slice(0, 20)} />
          {trace.explanations.length > 20 && <p>显示前 20 个标的，按代码排序。按日期查询可看完整持仓差异。</p>}
        </div>}
        <ol className="mt-2 space-y-1">{STAGES.map(([label, read]) => <Stage key={label} label={label} value={read(trace)} />)}</ol>
      </details>
    ))}
    {!showAll && rest > 0 && (
      <Button type="button" variant="outline" size="sm" onClick={() => setShowAll(true)}>显示其余 {rest} 次</Button>
    )}
  </section>
}

export function RunTrace({ accountId }: { accountId: string }) {
  const [traces, setTraces] = useState<RunTraceRecord[]>([])
  const [error, setError] = useState<string | null>(null)
  const [reached, setReached] = useState(false)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let live = true
    setError(null)
    fetchTraces(accountId).then((data) => { if (live) { setTraces(data.traces); setReached(true) } })
      .catch((e) => { if (live) setError(loadErrorZh(e, '加载运行追溯失败')) })
    return () => { live = false }
  }, [accountId, attempt])
  if (error && !reached) {
    return <Notice tone="error" role="alert" action={<Button type="button" variant="outline" size="sm" onClick={() => setAttempt((n) => n + 1)}><RotateCcw className="h-4 w-4 mr-1.5" aria-hidden />重试</Button>}>{error}</Notice>
  }
  // The first read is still on its way: an empty history is not stated yet.
  if (!reached) return <section aria-label="运行追溯"><h3>运行追溯</h3><p role="status">正在读取…</p></section>
  return <TraceTimeline traces={traces} />
}
