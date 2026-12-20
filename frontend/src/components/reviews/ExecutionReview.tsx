'use client'

import { useEffect, useState } from 'react'
import { reviews, type Reconciliation } from '@/lib/reviews-api'

const labels: Record<string, string> = { cost: '成本', unexecuted: '未执行', unexplained: '未解释', version_switch: '版本切换', manual_intervention: '人工干预', correction: '更正' }
const display = (value: unknown) => value == null ? '未提供' : typeof value === 'object' ? JSON.stringify(value) : String(value)

export function ExecutionReview({ accountId, version = 'visible_then', initial }: { accountId: string; version?: 'visible_then' | 'as_corrected'; initial?: Reconciliation }) {
  const [data, setData] = useState<Reconciliation | null>(initial ?? null)
  const [error, setError] = useState(false)
  useEffect(() => {
    if (initial) { setData(initial); return }
    reviews.reconciliation(accountId).then(setData).catch(() => setError(true))
  }, [accountId, initial])
  if (error) return <p role="alert">加载执行复盘失败</p>
  if (!data) return <p>正在加载执行复盘</p>
  const points = [...data.curve.reference, ...data.curve.account].filter((v): v is string => v !== null).map(Number).filter(Number.isFinite)
  const low = Math.min(...points)
  const span = Math.max(...points) - low || 1
  const x = (index: number) => data.curve.dates.length < 2 ? 0 : index * 600 / (data.curve.dates.length - 1)
  const y = (v: string) => 180 - (Number(v) - low) / span * 160
  return <section aria-label="执行复盘" className="space-y-3">
    <h2>执行复盘 · {version === 'visible_then' ? '当时可见' : '更正后'}</h2>
    {data.reference.status !== 'available' && <p>参考回测不可用：{data.reference.reason}</p>}
    {data.comparison_reason && <p>暂不能对账：{data.comparison_reason}</p>}
    {data.comparability && <p>公司行动：{data.comparability.corporate_actions === 'none_recorded' ? '账本未记录' : '未核实'}；归档复权口径：{data.comparability.adjustment === 'unknown' ? '未知' : data.comparability.adjustment}。账本未记录不代表没有发生。</p>}
    {version === 'as_corrected' && <p>执行记录不随经营条件的更正改变。</p>}
    <p>差额按账户减参考计算；未解释部分不作推断。</p>
    <p>总差额：{display(data.totals.total)} · 成本：{display(data.totals.costs)} · 未执行：{display(data.totals.unexecuted)} · 未解释：{display(data.totals.unexplained)}</p>
    <h3>逐日目标与权益</h3><table><thead><tr><th>日期</th><th>参考目标</th><th>账户目标</th><th>参考权益</th><th>账户权益</th><th>差额</th><th>成本</th><th>未执行</th><th>未解释</th></tr></thead><tbody>
      {data.days.map(day => <tr key={day.date}><td>{day.date}</td><td>{display(day.reference_target)}</td><td>{display(day.account_targets)}</td><td>{display(day.reference_equity)}</td><td>{display(day.account_equity)}</td><td>{display(day.difference)}</td><td>{display(day.costs)}</td><td>{display(day.unexecuted)}</td><td>{display(day.unexplained)}</td></tr>)}
    </tbody></table>
    <h3>差异依据</h3>{data.items.map((item, index) => <details key={`${item.date}-${item.kind}-${index}`}><summary>{item.date} · {labels[item.kind] ?? item.kind}：{item.amount}</summary><p>原因：{display(item.reason)}</p><p>订单：{display(item.orders)}</p><p>成交：{display(item.fills)}</p></details>)}
    <details><summary>账本与运行记录</summary><p>订单：{display(data.facts.orders)}</p><p>成交：{display(data.facts.fills)}</p><p>运行记录：{display(data.facts.traces)}</p></details>
    <h3>权益与事件</h3>
    {points.length > 0 && <svg viewBox="0 0 600 200" role="img" aria-label="参考与账户权益曲线">
      {[data.curve.reference, data.curve.account].map((series, seriesIndex) => series.slice(1).map((value, index) => {
        const prior = series[index]
        return value != null && prior != null && Number.isFinite(Number(value)) && Number.isFinite(Number(prior))
          ? <line key={`${seriesIndex}-${index}`} x1={x(index)} y1={y(prior)} x2={x(index + 1)} y2={y(value)} stroke={seriesIndex ? '#2563eb' : '#6b7280'} strokeDasharray={seriesIndex ? undefined : '4 3'} />
          : null
      }))}
      {data.curve.markers.map((marker, index) => {
        const day = data.curve.dates.indexOf(marker.date)
        return day < 0 ? null : <line key={index} x1={x(day)} x2={x(day)} y1="10" y2="190" stroke="#b45309"><title>{labels[marker.kind] ?? marker.kind}：{marker.label}</title></line>
      })}
    </svg>}
    <p>实线：账户；虚线：参考。缺日不连线。</p>
    <ul>{data.curve.dates.map((date, index) => <li key={date}>{date} · 参考：{display(data.curve.reference[index])} · 账户：{display(data.curve.account[index])}</li>)}</ul>
    <ul>{data.curve.markers.map((marker, index) => <li key={`${marker.date}-${index}`}>{marker.date} · {labels[marker.kind] ?? marker.kind}：{marker.label}</li>)}</ul>
  </section>
}
