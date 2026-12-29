'use client'

import { useEffect, useRef, useState } from 'react'
import { decimalValid, marginRatio, isoDate, marketFor, newKey, request, research, type Prefill, type RuleInput } from '@/lib/research-api'
import { researchZh } from '@/lib/research-zh'
import { keepFocusInside } from '@/lib/dialog-focus'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Notice } from '@/components/ui/notice'
import { Textarea } from '@/components/ui/textarea'
import { DatePicker } from '@/components/ui/date-picker'

export function WatchThesisDialog({ symbol, threadId, onClose }: { symbol: string; threadId: string | null; onClose: () => void }) {
  const [prefill, setPrefill] = useState<Prefill | null>(null)
  const [statement, setStatement] = useState('')
  const [counter, setCounter] = useState<string[]>([])
  const [choice, setChoice] = useState('none')
  const [threshold, setThreshold] = useState('')
  const [period, setPeriod] = useState('')
  const [note, setNote] = useState('')
  const [due, setDue] = useState('')
  const [direction, setDirection] = useState('')
  const [horizon, setHorizon] = useState('20')
  const [benchmark, setBenchmark] = useState('')
  const [key] = useState(newKey)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  const [watchId, setWatchId] = useState('')
  const [busy, setBusy] = useState(false)
  const panel = useRef<HTMLDivElement>(null)
  // The dialog takes focus when it opens and hands it back to the control that opened it (WAI-ARIA dialog pattern).
  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    panel.current?.focus()
    return () => opener?.focus()
  }, [])
  useEffect(() => {
    if (!threadId) return
    research.prefill(threadId, symbol).then(value => {
      if (value) { setPrefill(value); setStatement(value.statement ?? ''); setCounter(value.counter_evidence) }
      else setError('未取得报告预填内容，可自行填写')
    }).catch(() => setError('未取得报告预填内容，可自行填写'))
  }, [threadId, symbol])
  const selected = prefill?.conditions.find(c => c.key === choice)
  const submit = async () => {
    let rule: RuleInput | null = null
    if (choice === 'manual') rule = { kind: 'manual', due_at: isoDate(due), note }
    else if (choice === 'margin-percent') {
      const ratio = marginRatio(threshold)
      if (!ratio) return setError('请填写 0 到 100 之间的百分数')
      if (!/^\d{4}Q[1-4]$/.test(period)) return setError('请填写目标报告期，例如 2026Q3')
      rule = {kind: 'metric', metric: 'gross_margin_sq', operator: '>=', threshold: ratio, target_period: period, deadline_at: null}
    } else if (selected?.kind === 'metric') {
      if (!decimalValid(threshold)) { setError('基准值须为有效十进制数。'); return }
      if (!selected.metric || !selected.operator) { setError('条件缺少指标或比较方式，请选择其他条件。'); return }
      rule = { kind: 'metric', metric: selected.metric, operator: selected.operator, threshold: threshold.trim(), target_period: selected.target_period, deadline_at: null }
    } else if (selected) rule = { kind: 'manual', due_at: null, note: selected.label }
    if (direction && (!Number.isInteger(Number(horizon)) || Number(horizon) < 1 || Number(horizon) > 2520)) { setError('观察期需为 1 到 2520 根交易日。'); return }
    setBusy(true); setError('')
    try {
      const result = await request<{watch_item?: {id: string}}>('/research/watch-items', { market: marketFor(symbol), symbol, source_thread_id: threadId, statement: statement.trim() || null, counter_evidence: counter, rule, direction: direction || null, horizon_bars: direction ? Number(horizon) : null, benchmark: direction ? benchmark.trim() || null : null, idempotency_key: key })
      setWatchId(result?.watch_item?.id || '')
      setSaved(true)
    } catch (e) { setError(e instanceof Error ? e.message : '保存失败') } finally { setBusy(false) }
  }
  return <div role="dialog" aria-modal="true" aria-label="关注这条判断" className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm" onKeyDown={e => { if (e.key === 'Escape' && !busy) onClose(); keepFocusInside(e) }}>
    <div ref={panel} tabIndex={-1} className="max-h-[90vh] w-full max-w-xl space-y-4 overflow-y-auto rounded-xl border border-slate-200 bg-white p-6 shadow-2xl">
      <div className="flex items-start justify-between gap-4">
        <div className="space-y-1">
          <p className="text-xs font-medium tracking-widest text-blue-700">我的跟踪</p>
          <h2 className="text-lg font-semibold tracking-tight">关注这条判断 · {symbol}</h2>
        </div>
      </div>
      {saved ? <Notice tone="success" role="status">已保存。<a href={watchId ? '/stock/watchlist/' + encodeURIComponent(watchId) : '/stock/watchlist'} className="font-medium underline">{watchId && statement.trim() ? '查看这条判断并查找反例' : '查看我的跟踪'}</a></Notice> : <>
        <div className="space-y-1.5">
          <Label htmlFor="thesis-statement">候选理由</Label>
          <Textarea id="thesis-statement" rows={3} value={statement} onChange={e => setStatement(e.target.value)} />
        </div>
        <div className="space-y-1.5 rounded-lg border border-slate-200 bg-slate-50/70 p-3">
          <p className="text-xs font-medium text-slate-500">当前反例</p>
          {counter.length ? <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">{counter.map((c, i) => <li key={i}>{c}</li>)}</ul> : <p className="text-sm text-muted-foreground">暂无</p>}
        </div>
        <p className="rounded-lg border border-blue-100 bg-blue-50/60 px-3 py-2 text-xs text-blue-900">报告方向提议：{prefill?.source.action ?? '未提供'}。请自行确认，未选择则不记录方向。</p>
        <div className="space-y-1.5">
          <Label htmlFor="thesis-direction">确认方向</Label>
          <NativeSelect id="thesis-direction" value={direction} onChange={e => setDirection(e.target.value)}>
            <option value="">不确认方向</option>
            <option value="up">看涨</option>
            <option value="down">看跌</option>
            <option value="neutral">中性</option>
          </NativeSelect>
        </div>
        {direction && <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="thesis-horizon">观察期（交易日）</Label>
            <Input id="thesis-horizon" type="number" min="1" max="2520" value={horizon} onChange={e => setHorizon(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="thesis-benchmark">基准代码（可选）</Label>
            <Input id="thesis-benchmark" value={benchmark} onChange={e => setBenchmark(e.target.value)} />
          </div>
        </div>}
        <div className="space-y-1.5">
          <Label htmlFor="thesis-choice">观察条件</Label>
          <NativeSelect id="thesis-choice" value={choice} onChange={e => { const value = e.target.value; setChoice(value); setThreshold(value === 'margin-percent' ? '30' : prefill?.conditions.find(c => c.key === value)?.threshold ?? '') }}>
            <option value="none">只关注，不设条件</option>
            {marketFor(symbol) === 'CN' && <option value="margin-percent">单季毛利率不低于目标值（%）</option>}{prefill?.conditions.map(c => <option key={c.key} value={c.key}>{c.label}</option>)}<option value="manual">自己写一条（到期人工检查）</option>
          </NativeSelect>
        </div>
        {choice === 'margin-percent' && <div className="space-y-2 rounded-lg border bg-slate-50 p-3 text-sm">
          <p>按合并报表的单季营业收入和营业成本计算。</p>
          <p>{prefill?.margin_source === 'available' ? '季度数据源已配置，检查时核对可用性。' : '季度数据源暂不可用或未核实，可先保存待查，或改用人工复查。'}</p>
          <label className="block">目标毛利率（%）<Input inputMode="decimal" value={threshold} onChange={e => setThreshold(e.target.value)} /></label>
          <label className="block">目标报告期<Input placeholder="2026Q3" value={period} onChange={e => setPeriod(e.target.value.toUpperCase())} /></label>
        </div>}
        {selected && <div className="space-y-1.5 rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-sm text-slate-700">
          <p>报告期：{selected.target_period ?? '下次披露'}</p>
          <p>单位：{selected.unit ?? '未提供'}</p>
          <p>比较方式：{selected.operator ?? '人工检查'}</p>
          <p>数据可用性：{researchZh(selected.availability)}</p>
          {selected.kind === 'metric'
            ? <div className="space-y-1.5 pt-1"><Label htmlFor="thesis-threshold" className="text-xs">基准值</Label><Input id="thesis-threshold" inputMode="decimal" className="h-9 bg-white" value={threshold} onChange={e => setThreshold(e.target.value)} /></div>
            : <p>基准值：未提供</p>}
        </div>}
        {choice === 'manual' && <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="thesis-note">人工检查内容</Label>
            <Textarea id="thesis-note" rows={2} value={note} onChange={e => setNote(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label>到期日（可选）</Label>
            <DatePicker aria-label="到期日（可选）" value={due} onChange={setDue} clearable />
          </div>
        </div>}
        {error && <Notice tone="error" role="alert">{error}</Notice>}
        <div className="flex items-center gap-2">
          <Button type="button" disabled={busy} onClick={submit}>确认关注</Button>
          <button type="button" onClick={onClose} className="ml-3 underline">关闭</button>
        </div>
      </>}
      {saved && <div className="flex justify-end"><Button type="button" variant="outline" size="sm" onClick={onClose}>关闭</Button></div>}
    </div>
  </div>
}
