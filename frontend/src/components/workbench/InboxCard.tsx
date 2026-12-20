'use client'

import Link from 'next/link'
import { useState } from 'react'
import { InboxItem, recheckItem, snoozeItem } from '@/lib/workbench-api'

const focus = 'focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-700 focus-visible:outline-offset-2'

export function InboxCard({ item, onChange, writable = true }: { item: InboxItem; onChange?: () => void; writable?: boolean }) {
  const [until, setUntil] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function perform(action: () => Promise<unknown>) {
    setBusy(true)
    setError('')
    try { await action(); onChange?.() } catch (err) { setError(err instanceof Error ? err.message : '操作失败') } finally { setBusy(false) }
  }
  const watchId = item.watch_item_id
  const tracking = typeof watchId === 'string' && watchId.trim() ? `/watchlist/${encodeURIComponent(watchId)}` : null
  const href = item.kind === 'risk_limit' ? '/portfolio'
    : item.kind === 'review' && item.check_id?.trim() ? `/reviews/${encodeURIComponent(item.check_id)}`
    : tracking
  return <article className="min-w-0 rounded-lg border p-4 space-y-2 break-words" aria-label={item.title}>
    <h3 className="font-semibold">{href ? <Link className={`text-blue-700 underline ${focus}`} href={href}>{item.title}</Link> : item.title}</h3>
    <p>{item.market} {item.symbol} · {item.summary}</p>
    {item.conditions.length > 0 && <ul className="list-disc pl-5">{item.conditions.map((condition, index) => <li key={`${condition.rule_id}-${condition.target_period}-${index}`}>{condition.target_period} · {condition.outcome}{condition.value !== null && ` · ${condition.value}`}{condition.difference !== null && ` · 差额 ${condition.difference}`}</li>)}</ul>}
    {item.data_problem && <p>数据问题自 {item.data_problem.since} 起：{item.data_problem.detail || item.data_problem.code}</p>}
    {onChange && writable && item.status !== 'done' && <div className="flex flex-wrap items-end gap-2">
      {item.kind === 'data_problem' && watchId && <button className={`rounded border px-3 py-2 ${focus}`} disabled={busy} onClick={() => perform(() => recheckItem(watchId))}>补查</button>}
      <label className="text-sm">暂缓至 <input className="block max-w-full rounded border p-2" type="datetime-local" value={until} onChange={event => setUntil(event.target.value)} /></label>
      <button className={`rounded border px-3 py-2 ${focus}`} disabled={busy || !until} onClick={() => perform(() => snoozeItem(item.id, new Date(until).toISOString()))}>暂缓</button>
    </div>}
    {error && <p role="alert">{error}</p>}
  </article>
}
