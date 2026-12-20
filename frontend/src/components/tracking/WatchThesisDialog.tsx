'use client'

import { useEffect, useState } from 'react'
import { decimalValid, isoDate, marketFor, newKey, request, research, type Prefill, type RuleInput } from '@/lib/research-api'
import { researchZh } from '@/lib/research-zh'

export function WatchThesisDialog({ symbol, threadId, onClose }: { symbol: string; threadId: string | null; onClose: () => void }) {
  const [prefill, setPrefill] = useState<Prefill | null>(null)
  const [statement, setStatement] = useState('')
  const [counter, setCounter] = useState<string[]>([])
  const [choice, setChoice] = useState('none')
  const [threshold, setThreshold] = useState('')
  const [note, setNote] = useState('')
  const [due, setDue] = useState('')
  const [direction, setDirection] = useState('')
  const [horizon, setHorizon] = useState('20')
  const [benchmark, setBenchmark] = useState('')
  const [key] = useState(newKey)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  const [busy, setBusy] = useState(false)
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
    else if (selected?.kind === 'metric') {
      if (!decimalValid(threshold)) { setError('基准值须为有效十进制数。'); return }
      if (!selected.metric || !selected.operator) { setError('条件缺少指标或比较方式，请选择其他条件。'); return }
      rule = { kind: 'metric', metric: selected.metric, operator: selected.operator, threshold: threshold.trim(), target_period: selected.target_period, deadline_at: null }
    } else if (selected) rule = { kind: 'manual', due_at: null, note: selected.label }
    if (direction && (!Number.isInteger(Number(horizon)) || Number(horizon) < 1 || Number(horizon) > 2520)) { setError('观察期需为 1 到 2520 根交易日。'); return }
    setBusy(true); setError('')
    try {
      await request('/research/watch-items', { market: marketFor(symbol), symbol, source_thread_id: threadId, statement: statement.trim() || null, counter_evidence: counter, rule, direction: direction || null, horizon_bars: direction ? Number(horizon) : null, benchmark: direction ? benchmark.trim() || null : null, idempotency_key: key })
      setSaved(true)
    } catch (e) { setError(e instanceof Error ? e.message : '保存失败') } finally { setBusy(false) }
  }
  return <div role="dialog" aria-modal="true" aria-label="关注这条判断" className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
    <div className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded bg-white p-5 space-y-3">
      <h2 className="text-lg font-semibold">关注这条判断 · {symbol}</h2>
      {saved ? <p role="status">已保存。<a href="/stock/watchlist" className="text-blue-700">查看我的跟踪</a></p> : <>
        <label className="block">候选理由<textarea className="block w-full border" value={statement} onChange={e => setStatement(e.target.value)} /></label>
        <div><p>当前反例</p>{counter.length ? <ul>{counter.map((c, i) => <li key={i}>{c}</li>)}</ul> : <p>暂无</p>}</div>
        <p>报告方向提议：{prefill?.source.action ?? '未提供'}。请自行确认，未选择则不记录方向。</p>
        <label className="block">确认方向<select className="block w-full border" value={direction} onChange={e => setDirection(e.target.value)}><option value="">不确认方向</option><option value="up">看涨</option><option value="down">看跌</option><option value="neutral">中性</option></select></label>
        {direction && <><label className="block">观察期（交易日）<input type="number" min="1" max="2520" className="block w-full border" value={horizon} onChange={e => setHorizon(e.target.value)} /></label><label className="block">基准代码（可选）<input className="block w-full border" value={benchmark} onChange={e => setBenchmark(e.target.value)} /></label></>}
        <label className="block">观察条件<select className="block w-full border" value={choice} onChange={e => { const value = e.target.value; setChoice(value); setThreshold(prefill?.conditions.find(c => c.key === value)?.threshold ?? '') }}>
          <option value="none">只关注，不设条件</option>{prefill?.conditions.map(c => <option key={c.key} value={c.key}>{c.label}</option>)}<option value="manual">自己写一条（到期人工检查）</option>
        </select></label>
        {selected && <div className="space-y-1"><p>报告期：{selected.target_period ?? '下次披露'}</p><p>单位：{selected.unit ?? '未提供'}</p><p>比较方式：{selected.operator ?? '人工检查'}</p><p>数据可用性：{researchZh(selected.availability)}</p>{selected.kind === 'metric' ? <label>基准值<input className="block w-full border" value={threshold} onChange={e => setThreshold(e.target.value)} /></label> : <p>基准值：未提供</p>}</div>}
        {choice === 'manual' && <><label className="block">人工检查内容<textarea className="block w-full border" value={note} onChange={e => setNote(e.target.value)} /></label><label>到期日（可选）<input type="date" value={due} onChange={e => setDue(e.target.value)} /></label></>}
        {error && <p role="alert">{error}</p>}
        <button type="button" disabled={busy} onClick={submit} className="rounded bg-blue-700 px-3 py-2 text-white">确认关注</button>
      </>}
      <button type="button" onClick={onClose} className="ml-3 underline">关闭</button>
    </div>
  </div>
}
