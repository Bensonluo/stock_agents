'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { reviews, type MonthlyItem, type Preferences, type PreferenceResponse, type TimelineItem } from '@/lib/reviews-api'
import { reviewZh } from '@/lib/reviews-zh'

const empty: Preferences = { horizons: [], metrics: [], topics: [] }
const fields = [['symbol', '股票'], ['plan_id', '方案'], ['thesis_id', '理由'], ['from', '起始日期'], ['to', '结束日期']] as const
export function ReviewsIndex() {
  const [params, setParams] = useState<URLSearchParams | null>(null)
  const [items, setItems] = useState<TimelineItem[]>([])
  const [cursor, setCursor] = useState<string | null>(null)
  const [month, setMonth] = useState(new Date().toISOString().slice(0, 7))
  const [summary, setSummary] = useState<MonthlyItem[]>([])
  const [prefs, setPrefs] = useState<PreferenceResponse>({ preferences: null, version: 0 })
  const [draft, setDraft] = useState<Record<keyof Preferences, string>>({ horizons: '', metrics: '', topics: '' })
  const [error, setError] = useState('')
  useEffect(() => { setParams(new URLSearchParams(window.location.search)); reviews.preferences().then(x => { setPrefs(x); const p = x.preferences ?? empty; setDraft({ horizons: p.horizons.join(', '), metrics: p.metrics.join(', '), topics: p.topics.join(', ') }) }).catch(() => setError('加载偏好失败')) }, [])
  useEffect(() => { if (params) reviews.timeline(params).then(x => { setItems(x.items); setCursor(x.next_cursor) }).catch(() => setError('加载时间线失败')) }, [params])
  useEffect(() => { reviews.monthly(month).then(x => setSummary(x.items)).catch(() => setError('加载月度摘要失败')) }, [month])
  const update = (key: string, val: string) => {
    const next = new URLSearchParams(params ?? undefined); if (val) next.set(key, val); else next.delete(key); next.delete('cursor')
    window.history.replaceState(null, '', `${window.location.pathname}${next.size ? `?${next}` : ''}`); setParams(next)
  }
  const more = () => { if (!cursor || !params) return; const next = new URLSearchParams(params); next.set('cursor', cursor); reviews.timeline(next).then(x => { setItems(old => [...old, ...x.items]); setCursor(x.next_cursor) }).catch(() => setError('加载更多失败')) }
  const save = async () => { try { const split = (s: string) => s.split(',').map(x => x.trim()).filter(Boolean); const p = await reviews.save({ horizons: split(draft.horizons), metrics: split(draft.metrics), topics: split(draft.topics) }, prefs.version); setPrefs(p); setError('') } catch { setError('保存失败，记录可能已变化，请刷新后重试') } }
  const clear = async () => { try { const p = await reviews.clear(prefs.version); setPrefs(p); setDraft({ horizons: '', metrics: '', topics: '' }); setError('') } catch { setError('清除失败，记录可能已变化，请刷新后重试') } }
  return <><h1 className="text-2xl font-bold">复盘</h1>{error && <p role="alert">{error}</p>}
    <section><h2 className="text-xl">变化时间线</h2><div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">{fields.map(([key, label]) => <label key={key}>{label}<input className="block w-full border" type={key === 'from' || key === 'to' ? 'date' : 'text'} value={params?.get(key) ?? ''} onChange={e => update(key, e.target.value)} /></label>)}<label>类型<select className="block w-full border" value={params?.get('kind') ?? ''} onChange={e => update('kind', e.target.value)}><option value="">全部</option>{['system_judgment', 'adopted', 'counter_evidence', 'revision', 'check'].map(k => <option key={k} value={k}>{reviewZh(k)}</option>)}</select></label></div>
      <ul>{items.map(item => <li key={`${item.id}-${item.kind}`} className="my-2 break-words"><Link href={item.href} className="text-blue-700 underline">{item.symbol} · {reviewZh(item.kind)} · {item.summary}</Link> <time>{item.at}</time></li>)}</ul>{cursor && <button type="button" onClick={more}>查看更多</button>}</section>
    <section><h2 className="text-xl">月度摘要</h2><label>月份<input type="month" value={month} onChange={e => setMonth(e.target.value)} /></label>{summary.map(item => <p key={`${item.symbol}-${item.at}`} className="break-words"><Link href={item.href}>{item.symbol} · {item.statement}</Link> · 范围：{item.sample_scope.watch_items} 项 · 反例：{item.counter_evidence.join('；') || '暂无'}</p>)}</section>
    <section><h2 className="text-xl">已确认的研究偏好</h2><p>只保存自己确认的内容，不推断风险承受能力。</p>{([['horizons', '研究期限'], ['metrics', '指标'], ['topics', '关注主题']] as const).map(([key, label]) => <label key={key} className="block">{label}（逗号分隔）<input className="block w-full border" value={draft[key]} onChange={e => setDraft({ ...draft, [key]: e.target.value })} /></label>)}<button type="button" onClick={save}>保存偏好</button> <button type="button" onClick={clear}>清除偏好</button></section></>
}
