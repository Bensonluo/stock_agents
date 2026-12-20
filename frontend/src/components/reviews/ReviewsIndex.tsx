'use client'

import { useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import { CalendarRange, History, SlidersHorizontal } from 'lucide-react'
import { reviews, type MonthlyItem, type Preferences, type PreferenceResponse, type TimelineItem } from '@/lib/reviews-api'
import { reviewZh } from '@/lib/reviews-zh'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Notice } from '@/components/ui/notice'

const empty: Preferences = { horizons: [], metrics: [], topics: [] }
const fields = [['symbol', '股票'], ['plan_id', '方案'], ['thesis_id', '理由'], ['from', '起始日期'], ['to', '结束日期']] as const
export function ReviewsIndex() {
  const [params, setParams] = useState<URLSearchParams | null>(null)
  const [items, setItems] = useState<TimelineItem[]>([])
  const [cursor, setCursor] = useState<string | null>(null)
  const [month, setMonth] = useState(new Date().toISOString().slice(0, 7))
  const [summary, setSummary] = useState<MonthlyItem[]>([])
  const [timelineState, setTimelineState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [monthlyState, setMonthlyState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [moreError, setMoreError] = useState('')
  const [loadingMore, setLoadingMore] = useState(false)
  const timelineGeneration = useRef(0)
  const monthlyGeneration = useRef(0)
  const [prefs, setPrefs] = useState<PreferenceResponse>({ preferences: null, version: 0 })
  const [draft, setDraft] = useState<Record<keyof Preferences, string>>({ horizons: '', metrics: '', topics: '' })
  const [error, setError] = useState('')
  useEffect(() => { setParams(new URLSearchParams(window.location.search)); reviews.preferences().then(x => { setPrefs(x); const p = x.preferences ?? empty; setDraft({ horizons: p.horizons.join(', '), metrics: p.metrics.join(', '), topics: p.topics.join(', ') }) }).catch(() => setError('加载偏好失败')) }, [])
  useEffect(() => {
    if (!params) return
    const current = timelineGeneration
    const generation = ++current.current
    setTimelineState('loading'); setCursor(null); setMoreError(''); setLoadingMore(false)
    reviews.timeline(params).then(x => {
      if (timelineGeneration.current !== generation) return
      setItems(x.items); setCursor(x.next_cursor); setTimelineState('ready')
    }).catch(() => { if (timelineGeneration.current === generation) setTimelineState('error') })
    return () => { if (current.current === generation) current.current++ }
  }, [params])
  useEffect(() => {
    const current = monthlyGeneration
    const generation = ++current.current
    setMonthlyState('loading')
    reviews.monthly(month).then(x => {
      if (monthlyGeneration.current !== generation) return
      setSummary(x.items); setMonthlyState('ready')
    }).catch(() => { if (monthlyGeneration.current === generation) setMonthlyState('error') })
    return () => { if (current.current === generation) current.current++ }
  }, [month])
  const update = (key: string, val: string) => {
    timelineGeneration.current++
    const next = new URLSearchParams(params ?? undefined); if (val) next.set(key, val); else next.delete(key); next.delete('cursor')
    window.history.replaceState(null, '', `${window.location.pathname}${next.size ? `?${next}` : ''}`); setParams(next)
  }
  const more = () => {
    if (!cursor || !params || loadingMore) return
    const generation = timelineGeneration.current
    const next = new URLSearchParams(params); next.set('cursor', cursor)
    setLoadingMore(true); setMoreError('')
    reviews.timeline(next).then(x => {
      if (timelineGeneration.current !== generation) return
      setItems(old => [...old, ...x.items]); setCursor(x.next_cursor)
    }).catch(() => { if (timelineGeneration.current === generation) setMoreError('加载更多失败') })
      .finally(() => { if (timelineGeneration.current === generation) setLoadingMore(false) })
  }
  const save = async () => { try { const split = (s: string) => s.split(',').map(x => x.trim()).filter(Boolean); const p = await reviews.save({ horizons: split(draft.horizons), metrics: split(draft.metrics), topics: split(draft.topics) }, prefs.version); setPrefs(p); setError('') } catch { setError('保存失败，记录可能已变化，请刷新后重试') } }
  const clear = async () => { try { const p = await reviews.clear(prefs.version); setPrefs(p); setDraft({ horizons: '', metrics: '', topics: '' }); setError('') } catch { setError('清除失败，记录可能已变化，请刷新后重试') } }
  return <div className="min-w-0 space-y-6">
    {error && <Notice tone="error" role="alert">{error}</Notice>}
    <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="p-5 pb-4">
        <CardTitle className="flex items-center gap-2 text-base"><History className="h-4 w-4 text-blue-600" />变化时间线</CardTitle>
        <CardDescription>按股票、方案或时间回看判断发生过的变化。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 p-5 pt-0">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {fields.map(([key, label]) => <div key={key} className="space-y-1.5">
            <Label htmlFor={`timeline-${key}`} className="text-xs text-muted-foreground">{label}</Label>
            <Input id={`timeline-${key}`} className="h-9" type={key === 'from' || key === 'to' ? 'date' : 'text'} value={params?.get(key) ?? ''} onChange={e => update(key, e.target.value)} />
          </div>)}
          <div className="space-y-1.5">
            <Label htmlFor="timeline-kind" className="text-xs text-muted-foreground">类型</Label>
            <NativeSelect id="timeline-kind" className="h-9" value={params?.get('kind') ?? ''} onChange={e => update('kind', e.target.value)}>
              <option value="">全部</option>
              {['system_judgment', 'adopted', 'counter_evidence', 'revision', 'check'].map(k => <option key={k} value={k}>{reviewZh(k)}</option>)}
            </NativeSelect>
          </div>
        </div>
        {timelineState === 'loading' ? <p role="status" className="text-sm text-muted-foreground">正在加载时间线…</p>
          : timelineState === 'error' ? <Notice tone="error" role="alert">加载时间线失败</Notice>
          : items.length === 0
          ? <EmptyState icon={History} title="没有符合条件的变化记录。" />
          : <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white">
              {items.map(item => <li key={`${item.id}-${item.kind}`} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 px-3 py-2.5 break-words">
                <Link href={item.href} className="min-w-0 flex-1 text-sm text-blue-700 hover:underline">{item.symbol} · {reviewZh(item.kind)} · {item.summary}</Link>
                <time className="text-xs tabular-nums text-muted-foreground">{item.at}</time>
              </li>)}
            </ul>}
        {moreError && <Notice tone="error" role="alert">{moreError}</Notice>}
        {timelineState === 'ready' && cursor && <div className="flex justify-center"><Button type="button" variant="outline" size="sm" disabled={loadingMore} onClick={more}>{loadingMore ? '加载中…' : '查看更多'}</Button></div>}
      </CardContent>
    </Card>
    <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="flex flex-col gap-3 p-5 pb-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <CardTitle className="flex items-center gap-2 text-base"><CalendarRange className="h-4 w-4 text-blue-600" />月度摘要</CardTitle>
          <CardDescription>按月份查看判断与反例的对照。</CardDescription>
        </div>
        <div className="flex items-center gap-2">
          <Label htmlFor="review-month" className="text-xs text-muted-foreground">月份</Label>
          <Input id="review-month" type="month" className="h-9 w-auto" value={month} onChange={e => { monthlyGeneration.current++; setMonth(e.target.value) }} />
        </div>
      </CardHeader>
      <CardContent className="p-5 pt-0">
        {monthlyState === 'loading' ? <p role="status" className="text-sm text-muted-foreground">正在加载月度摘要…</p>
          : monthlyState === 'error' ? <Notice tone="error" role="alert">加载月度摘要失败</Notice>
          : summary.length === 0
          ? <EmptyState icon={CalendarRange} title="这个月还没有摘要条目。" />
          : <ul className="space-y-2">{summary.map(item => <li key={`${item.symbol}-${item.at}`} className="rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm break-words">
              <p className="text-slate-700"><Link href={item.href} className="text-blue-700 hover:underline">{item.symbol} · {item.statement}</Link> · 范围：{item.sample_scope.watch_items} 项 · 反例：{item.counter_evidence.join('；') || '暂无'}</p>
            </li>)}</ul>}
      </CardContent>
    </Card>
    <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="p-5 pb-4">
        <CardTitle className="flex items-center gap-2 text-base"><SlidersHorizontal className="h-4 w-4 text-blue-600" />已确认的研究偏好</CardTitle>
        <CardDescription>只保存自己确认的内容，不推断风险承受能力。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 p-5 pt-0">
        <div className="grid gap-3 sm:grid-cols-3">
          {([['horizons', '研究期限'], ['metrics', '指标'], ['topics', '关注主题']] as const).map(([key, label]) => <div key={key} className="space-y-1.5">
            <Label htmlFor={`pref-${key}`} className="text-xs text-muted-foreground">{label}（逗号分隔）</Label>
            <Input id={`pref-${key}`} className="h-9" value={draft[key]} onChange={e => setDraft({ ...draft, [key]: e.target.value })} />
          </div>)}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" onClick={save}>保存偏好</Button>
          <Button type="button" size="sm" variant="outline" onClick={clear}>清除偏好</Button>
        </div>
      </CardContent>
    </Card>
  </div>
}
