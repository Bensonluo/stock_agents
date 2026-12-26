'use client'

import { useEffect, useState } from 'react'
import { Activity, RotateCcw } from 'lucide-react'
import { reviews, type Reconciliation } from '@/lib/reviews-api'
import { Card, CardContent, CardDescription, CardHeader } from '@/components/ui/card'
import { PageSkeleton } from '@/components/ui/skeleton'
import { Table, TBody, TD, TH, THead, TR } from '@/components/ui/table'
import { Button } from '@/components/ui/button'
import { loadErrorZh } from '@/lib/api-error'
import { pairsReading } from '@/lib/compact-reading'

const labels: Record<string, string> = { cost: '成本', unexecuted: '未执行', unexplained: '未解释', version_switch: '版本切换', manual_intervention: '人工干预', correction: '更正' }
const display = (value: unknown) => value == null ? '未提供' : typeof value === 'object' ? pairsReading(value) : String(value)

export function ExecutionReview({ accountId, version = 'visible_then', initial }: { accountId: string; version?: 'visible_then' | 'as_corrected'; initial?: Reconciliation }) {
  const [data, setData] = useState<Reconciliation | null>(initial ?? null)
  const [error, setError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    if (initial) { setData(initial); return }
    setError(null)
    reviews.reconciliation(accountId).then(setData).catch((e) => setError(loadErrorZh(e, '加载执行复盘失败')))
  }, [accountId, initial, attempt])
  if (error && !data) return <Notice tone="error" role="alert" action={<Button type="button" variant="outline" size="sm" onClick={() => setAttempt((n) => n + 1)}><RotateCcw className="h-4 w-4 mr-1.5" aria-hidden />重试</Button>}>{error}</Notice>
  if (!data) return <PageSkeleton cards={0} rows={5} label="正在加载执行复盘…" />
  const points = [...data.curve.reference, ...data.curve.account].filter((v): v is string => v !== null).map(Number).filter(Number.isFinite)
  const low = Math.min(...points)
  const span = Math.max(...points) - low || 1
  const x = (index: number) => data.curve.dates.length < 2 ? 0 : index * 600 / (data.curve.dates.length - 1)
  const y = (v: string) => 180 - (Number(v) - low) / span * 160
  return <Card className="border-slate-200/80 shadow-sm">
    <section aria-label="执行复盘" className="space-y-4">
      <CardHeader className="p-5 pb-3">
        <h2 className="flex items-center gap-2 text-base font-semibold"><Activity className="h-4 w-4 text-blue-600" />执行复盘 · {version === 'visible_then' ? '当时可见' : '更正后'}</h2>
        <CardDescription>逐日对照参考目标与账户权益，拆分差额来源。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 p-5 pt-0">
        {data.reference.status !== 'available' && <Notice tone="warning">参考回测不可用：{data.reference.reason}</Notice>}
        {data.comparison_reason && <Notice tone="warning">暂不能对账：{data.comparison_reason}</Notice>}
        {data.comparability && <p className="rounded-md bg-slate-50 px-3 py-2 text-sm text-slate-700 break-words">公司行动：{data.comparability.corporate_actions === 'none_recorded' ? '账本未记录' : '未核实'}；归档复权口径：{data.comparability.adjustment === 'unknown' ? '未知' : data.comparability.adjustment}。账本未记录不代表没有发生。</p>}
        {version === 'as_corrected' && <p className="text-sm text-slate-700">执行记录不随经营条件的更正改变。</p>}
        <p className="text-xs text-muted-foreground">差额按账户减参考计算；未解释部分不作推断。</p>
        <p className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-medium tabular-nums text-slate-800 break-words">总差额：{display(data.totals.total)} · 成本：{display(data.totals.costs)} · 未执行：{display(data.totals.unexecuted)} · 未解释：{display(data.totals.unexplained)}</p>
        <div className="space-y-2">
          <h3 className="text-sm font-semibold text-slate-900">逐日目标与权益</h3>
          <Table minWidth="min-w-[900px]">
            <THead><TR><TH>日期</TH><TH>参考目标</TH><TH>账户目标</TH><TH>参考权益</TH><TH>账户权益</TH><TH>差额</TH><TH>成本</TH><TH>未执行</TH><TH>未解释</TH></TR></THead>
            <TBody>
              {data.days.map(day => <TR key={day.date}><TD className="whitespace-nowrap">{day.date}</TD><TD>{display(day.reference_target)}</TD><TD>{display(day.account_targets)}</TD><TD>{display(day.reference_equity)}</TD><TD>{display(day.account_equity)}</TD><TD>{display(day.difference)}</TD><TD>{display(day.costs)}</TD><TD>{display(day.unexecuted)}</TD><TD>{display(day.unexplained)}</TD></TR>)}
            </TBody>
          </Table>
        </div>
        <div className="space-y-2">
          <h3 className="text-sm font-semibold text-slate-900">差异依据</h3>
          <div className="space-y-1.5">
            {data.items.map((item, index) => <details key={`${item.date}-${item.kind}-${index}`} className="rounded-lg border border-slate-200 bg-white">
              <summary className="cursor-pointer px-3 py-2 text-sm font-medium text-slate-700 hover:text-slate-900">{item.date} · {labels[item.kind] ?? item.kind}：{item.amount}</summary>
              <div className="space-y-1 border-t border-slate-100 px-3 py-2 text-sm text-slate-600 break-words"><p>原因：{display(item.reason)}</p><p>订单：{display(item.orders)}</p><p>成交：{display(item.fills)}</p></div>
            </details>)}
          </div>
        </div>
        <details className="rounded-lg border border-slate-200 bg-slate-50/60">
          <summary className="cursor-pointer px-3 py-2 text-sm font-medium text-slate-700 hover:text-slate-900">账本与运行记录</summary>
          <div className="space-y-1 border-t border-slate-100 px-3 py-2 text-sm text-slate-600 break-words"><p>订单：{display(data.facts.orders)}</p><p>成交：{display(data.facts.fills)}</p><p>运行记录：{display(data.facts.traces)}</p></div>
        </details>
        <div className="space-y-2">
          <h3 className="text-sm font-semibold text-slate-900">权益与事件</h3>
          {points.length > 0 && <div className="rounded-lg border border-slate-200 bg-white p-2">
            <svg viewBox="0 0 600 200" role="img" aria-label="参考与账户权益曲线" className="h-auto w-full">
              {[data.curve.reference, data.curve.account].map((series, seriesIndex) => series.slice(1).map((value, index) => {
                const prior = series[index]
                return value != null && prior != null && Number.isFinite(Number(value)) && Number.isFinite(Number(prior))
                  ? <line key={`${seriesIndex}-${index}`} x1={x(index)} y1={y(prior)} x2={x(index + 1)} y2={y(value)} stroke={seriesIndex ? '#2563eb' : '#6b7280'} strokeDasharray={seriesIndex ? undefined : '4 3'} strokeWidth="1.5" />
                  : null
              }))}
              {data.curve.markers.map((marker, index) => {
                const day = data.curve.dates.indexOf(marker.date)
                return day < 0 ? null : <line key={index} x1={x(day)} x2={x(day)} y1="10" y2="190" stroke="#b45309" strokeDasharray="2 2"><title>{labels[marker.kind] ?? marker.kind}：{marker.label}</title></line>
              })}
            </svg>
          </div>}
          <p className="text-xs text-muted-foreground">实线：账户；虚线：参考。缺日不连线。</p>
          <ul className="max-h-64 space-y-1 overflow-y-auto rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs tabular-nums text-slate-600">{data.curve.dates.map((date, index) => <li key={date}>{date} · 参考：{display(data.curve.reference[index])} · 账户：{display(data.curve.account[index])}</li>)}</ul>
          <ul className="space-y-1 rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 text-xs text-amber-900">{data.curve.markers.map((marker, index) => <li key={`${marker.date}-${index}`}>{marker.date} · {labels[marker.kind] ?? marker.kind}：{marker.label}</li>)}</ul>
        </div>
      </CardContent>
    </section>
  </Card>
}

import { Notice } from '@/components/ui/notice'