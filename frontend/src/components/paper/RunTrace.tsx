'use client'

import { useEffect, useState } from 'react'
import { fetchTraces, type RunTraceRecord } from '@/lib/trace-api'

export function TraceTimeline({ traces }: { traces: RunTraceRecord[] }) {
  return <section aria-label="运行追溯"><h3>运行追溯</h3>
    {traces.length === 0 && <p>暂无运行记录</p>}
    {traces.map((trace) => <article key={`${trace.cycle_date}-${trace.kind}`}>
      <h4>{trace.cycle_date} · {trace.kind === 'manual' ? '手动调仓' : '自动运行'}</h4>
      {trace.status === 'paused' && <p>仍按收盘估值；允许手动调仓，不允许自动调仓</p>}
      <p>重跑 {trace.rerun_count} 次</p>
      {trace.time_precision === 'date_only' && <p>行情仅提供日期，未提供开盘与收盘的具体时间。</p>}
      {trace.status === 'incomplete' && <p>待排查：运行记录未完整写入。</p>}
      <ol>{[
        ['信号截止', trace.data_cutoff ?? '未记录'],
        ['目标', trace.target], ['约束后目标', trace.constrained_target],
        ['拟下订单', trace.intended_orders], ['拒绝', trace.rejects],
        ['模拟成交', trace.fills], ['收盘估值', trace.close_marks],
        ['手动干预', trace.manual_interventions],
      ].map(([label, value]) => <li key={String(label)}>{String(label)}：{typeof value === 'string' ? value : <pre className="whitespace-pre-wrap break-words overflow-x-auto max-w-full">{JSON.stringify(value, null, 2)}</pre>}</li>)}</ol>
    </article>)}
  </section>
}

export function RunTrace({ accountId }: { accountId: string }) {
  const [traces, setTraces] = useState<RunTraceRecord[]>([])
  const [error, setError] = useState(false)
  useEffect(() => {
    let live = true
    fetchTraces(accountId).then((data) => { if (live) setTraces(data.traces) })
      .catch(() => { if (live) setError(true) })
    return () => { live = false }
  }, [accountId])
  return error ? <p role="alert">加载运行追溯失败</p> : <TraceTimeline traces={traces} />
}
