'use client'

import { useRef, useState } from 'react'
import Link from 'next/link'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Notice } from '@/components/ui/notice'
import { Textarea } from '@/components/ui/textarea'
import { decimalValid, marginRatio, newKey, request, type ReviewTask } from '@/lib/research-api'
import { researchZh } from '@/lib/research-zh'
import { readingValue } from '@/lib/review-reading'

const labels: Record<string, string> = {
  maintain: '维持', confirm: '确认已复查', note: '继续查证', end: '结束跟踪',
  revise: '修订并设置下期', complete: '完成人工复查', next: '设置下一期', snooze: '暂缓',
}

export function ReviewActions({ task, reload, canContinue = false, compact = false }: {
  task: ReviewTask; reload: () => void; canContinue?: boolean; compact?: boolean
}) {
  const [reason, setReason] = useState('')
  const [period, setPeriod] = useState('')
  const [due, setDue] = useState('')
  const margin = task.rule?.metric === 'gross_margin_sq'
  const unit = task.rule?.unit ?? (margin ? 'ratio' : null)
  const [limit, setLimit] = useState(() => margin && task.rule?.threshold != null
    ? String(Number((Number(task.rule.threshold) * 100).toFixed(8))) : task.rule?.threshold ?? '')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [continuing, setContinuing] = useState(false)
  const retry = useRef({ key: '', body: '' })
  const manual = task.kind === 'manual_due'
  const completed = task.status === 'done'
  const actions = completed ? (canContinue ? ['next'] : []) : task.actions.filter(a =>
    a in labels && !(compact && a === 'snooze') && (a !== 'revise' || Boolean(task.rule?.metric)))
  if (!actions.length || task.kind === 'data_problem') return null
  const submit = async (action: string) => {
    if (busy) return
    if (action !== 'snooze' && action !== 'next' && !reason.trim()) return setError('请填写复查理由或查证笔记')
    let new_rule
    if (action === 'next' || action === 'revise' || (continuing && ['confirm', 'complete', 'maintain'].includes(action))) {
      if (manual) {
        if (!due || new Date(due).valueOf() <= Date.now()) return setError('请选择未来的日期')
        new_rule = { kind: 'manual', due_at: new Date(due).toISOString(), note: task.reason }
      } else {
        const threshold = margin ? marginRatio(limit) : limit.trim()
        if (!task.rule?.metric || !threshold || !decimalValid(threshold) || !/^\d{4}Q[1-4]$/.test(period) || period <= task.target_period)
          return setError('请填写下期报告期（如 2026Q4）和有效的基准值')
        new_rule = { kind: 'metric', metric: task.rule.metric, operator: task.rule.operator, threshold, target_period: period }
      }
    }
    if (action === 'end' && !window.confirm('结束后将归档这条跟踪，确定结束？')) return
    if (action === 'snooze' && (!due || new Date(due).valueOf() <= Date.now())) return setError('请选择未来的暂缓时间')
    const body = { action, reason: reason.trim(), expected_version: task.version, new_rule,
      snooze_until: action === 'snooze' ? new Date(due).toISOString() : undefined }
    const serialized = JSON.stringify(body)
    if (retry.current.body !== serialized) retry.current = { key: newKey(), body: serialized }
    setBusy(true)
    setError('')
    try {
      await request('/research/inbox/' + encodeURIComponent(task.id) + '/resolve', { ...body, idempotency_key: retry.current.key })
      reload()
    } catch (e) { setError(e instanceof Error ? e.message : '保存失败') } finally { setBusy(false) }
  }
  return <details open={!compact && !completed} className="space-y-2 rounded-lg border border-blue-100 bg-blue-50/40 p-3 text-sm">
    <summary className="cursor-pointer font-medium text-slate-800">
      {completed ? '设置下一期' : task.status === 'snoozed' ? '已暂缓' : '处理复查'} · {task.target_period} {researchZh(task.outcome)}
      {task.rule && ' · 条件 v' + task.rule.version}
    </summary>
    {manual && <p>{task.reason}</p>}
    {task.rule?.metric && <p>{researchZh(task.rule.metric)} {task.rule.operator} {readingValue(task.rule.threshold, unit)} · 实际 {readingValue(task.value, unit)}</p>}
    {!completed && <Textarea aria-label="原因或查证笔记" placeholder="填写复查理由或查证笔记" rows={2} value={reason} onChange={e => setReason(e.target.value)} />}
    {!completed && (manual || task.rule?.metric) && <label className="flex items-center gap-2"><input type="checkbox" checked={continuing} onChange={e => setContinuing(e.target.checked)} />办结后设置下一期</label>}
    {(continuing || completed) && !manual && <div className="grid gap-2 sm:grid-cols-2">
      <label>下一报告期<Input placeholder="2026Q4" value={period} onChange={e => setPeriod(e.target.value.toUpperCase())} /></label>
      <label>{margin ? '目标毛利率（%）' : '基准值'}<Input value={limit} inputMode="decimal" onChange={e => setLimit(e.target.value)} /></label>
    </div>}
    {((!compact && !completed) || (manual && (continuing || completed))) &&
      <label className="block text-xs">{manual && (continuing || completed) ? '下一复查时间' : '暂缓至'}<Input type="datetime-local" value={due} onChange={e => setDue(e.target.value)} /></label>}
    <div className="flex flex-wrap items-center gap-2">
      {actions.map(action => <Button key={action} size="sm" variant={['confirm', 'maintain', 'next', 'complete'].includes(action) ? 'default' : 'outline'}
        disabled={busy} type="button" onClick={() => action === 'revise' && !continuing ? setContinuing(true) : submit(action)}>{labels[action]}</Button>)}
      {task.check_id && <Link className="text-xs text-blue-700 underline" href={'/reviews/' + encodeURIComponent(task.check_id)}>查看本期证据</Link>}
    </div>
    {error && <Notice role="alert" tone="error">{error} <button onClick={reload} className="underline">重新读取</button></Notice>}
  </details>
}
