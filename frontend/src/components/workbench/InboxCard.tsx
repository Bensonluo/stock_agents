'use client'

import Link from 'next/link'
import { useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Notice } from '@/components/ui/notice'
import { InboxItem, recheckItem, snoozeItem } from '@/lib/workbench-api'
import { readingValue } from '@/lib/review-reading'
import { marketZh } from '@/lib/key-vocabulary'
import { ReviewActions } from '@/components/tracking/ReviewActions'
import type { ReviewTask } from '@/lib/research-api'
import { researchZh } from '@/lib/research-zh'
import { SNOOZE_PRESETS, snoozeAt } from '@/lib/snooze-presets'

const KIND_NAMES: Record<InboxItem['kind'], string> = {
  review: '复查',
  data_problem: '数据问题',
  manual_due: '人工复查到期',
  risk_limit: '风险上限',
}

const KIND_STYLES: Record<InboxItem['kind'], string> = {
  review: 'border-blue-200 bg-blue-50 text-blue-700',
  data_problem: 'border-amber-200 bg-amber-50 text-amber-800',
  manual_due: 'border-indigo-200 bg-indigo-50 text-indigo-700',
  risk_limit: 'border-rose-200 bg-rose-50 text-rose-700',
}

const STATUS_NAMES: Record<InboxItem['status'], string> = {
  open: '待处理',
  snoozed: '已暂缓',
  done: '已完成',
}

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
  const portfolio = item.evidence?.portfolio_id
  const limit = item.evidence?.limit_id
  const riskTarget = typeof portfolio === 'string' && portfolio && typeof limit === 'string' && limit
    ? '/portfolio?' + new URLSearchParams({ portfolio_id: portfolio, limit_id: limit })
    : '/portfolio'
  const href = item.kind === 'risk_limit' ? riskTarget
    : item.kind === 'review' && item.check_id?.trim() ? `/reviews/${encodeURIComponent(item.check_id)}`
    : tracking
  return <article aria-label={item.title} className="min-w-0 space-y-2.5 rounded-lg border border-slate-200 bg-white p-4 break-words shadow-sm transition-colors hover:border-slate-300">
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      <Badge variant="outline" className={KIND_STYLES[item.kind]}>{KIND_NAMES[item.kind]}</Badge>
      <span className="font-medium text-slate-600">{marketZh(item.market)} {item.symbol}</span>
      {item.status !== 'open' && <span className="text-slate-500">{STATUS_NAMES[item.status]}</span>}
    </div>
    <h3 className="text-sm font-semibold leading-snug text-slate-900">
      {href ? <Link className="rounded-sm underline-offset-4 transition-colors hover:text-blue-700 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2" href={href}>{item.title}</Link> : item.title}
    </h3>
    <p className="text-sm text-slate-600">{item.summary}</p>
    {item.conditions.length > 0 && <ul className="space-y-1 rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-600">{item.conditions.map((condition, index) => {
      const unit = condition.rule?.unit ?? (condition.rule?.metric === 'gross_margin_sq' ? 'ratio' : undefined)
      return <li key={condition.id ?? `${condition.rule_id}-${condition.target_period}-${index}`}>
        {condition.target_period} · {condition.id ? researchZh(condition.outcome) : condition.outcome}
        {condition.value !== null && ` · ${readingValue(condition.value,unit)}`}
        {condition.difference !== null && ` · 差额 ${readingValue(condition.difference,unit,true)}`}
      </li>
    })}</ul>}
    {writable && onChange && item.conditions.map(c => c.id && c.actions && c.version &&
      <ReviewActions key={c.id + c.version} task={c as ReviewTask} reload={onChange} compact={item.conditions.length === 1} />)}
    {item.data_problem && <p className="rounded-md border border-amber-200 bg-amber-50/70 px-3 py-2 text-xs text-amber-900">数据问题自 {item.data_problem.since} 起：{item.data_problem.detail || item.data_problem.code}</p>}
    {onChange && writable && item.status !== 'done' && (item.conditions.length <= 1 || item.kind === 'data_problem') && <div className="flex flex-wrap items-end gap-2 border-t border-slate-100 pt-3">
      {item.kind === 'data_problem' && watchId && <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => perform(() => recheckItem(watchId))}><RefreshCw className="mr-1.5 h-3.5 w-3.5" aria-hidden />补查</Button>}
      <div className="space-y-1">
        <Label htmlFor={`snooze-${item.id}`} className="text-xs text-muted-foreground">暂缓至</Label>
        <Input id={`snooze-${item.id}`} className="h-9 w-auto" type="datetime-local" value={until} onChange={event => setUntil(event.target.value)} />
        <div role="group" aria-label="暂缓到" className="flex flex-wrap gap-1.5 pt-0.5">
          {SNOOZE_PRESETS.map(([preset, name]) => <button
            key={preset}
            type="button"
            disabled={busy}
            onClick={() => { const at = snoozeAt(preset); if (at) setUntil(at) }}
            className="rounded-md border border-slate-200 px-2 py-0.5 text-xs text-slate-600 transition-colors hover:border-blue-300 hover:text-blue-700 disabled:opacity-50"
          >{name}</button>)}
        </div>
      </div>
      <Button type="button" size="sm" disabled={busy || !until} onClick={() => perform(() => snoozeItem(item.id, new Date(until).toISOString(), item.version))}>暂缓</Button>
    </div>}
    {error && <Notice tone="error" role="alert">{error}</Notice>}
  </article>
}
