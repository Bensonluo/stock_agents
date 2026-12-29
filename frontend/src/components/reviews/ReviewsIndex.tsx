'use client'

import { useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import { CalendarRange, History, RotateCcw, SlidersHorizontal } from 'lucide-react'
import { reviews, type MonthlyReport, type Preferences, type PreferenceResponse, type TimelineItem } from '@/lib/reviews-api'
import { MonthlyBreakdown, OutcomeNote } from './MonthlyBreakdown'
import { reviewZh } from '@/lib/reviews-zh'
import { loadErrorZh } from '@/lib/api-error'
import { LIST_SEPARATORS } from '@/lib/parse'
import { Button } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { DatePicker } from '@/components/ui/date-picker'
import { NativeSelect } from '@/components/ui/native-select'
import { Notice } from '@/components/ui/notice'
import { MonthPicker } from '@/components/ui/month-picker'
import { ReadOnlyNotice } from '@/components/tracking/ReadOnlyNotice'
import { useWorkspace } from '@/components/tracking/Workspace'

const empty: Preferences = { horizons: [], metrics: [], topics: [] }
// The label names the field and stays; the example inside it goes away once the reader types.
const fields = [['symbol', '股票', '如 AAPL、600519'], ['plan_id', '方案', '方案编号'], ['thesis_id', '理由', '理由编号']] as const
// The two dates of the range, read in the page's words rather than as a browser's own date box.
const dates = [['from', '起始日期'], ['to', '结束日期']] as const
const splitList = (value: string): string[] =>
  value.split(LIST_SEPARATORS).map((item) => item.trim()).filter(Boolean)

// The keys of the address that narrow the timeline; any one of them set means the list is filtered.
const TIMELINE_FILTER_KEYS = ['symbol', 'plan_id', 'thesis_id', 'from', 'to', 'kind']
// How long the typing rests before a text filter asks the timeline, so a typed code or name
// costs one request rather than one a keystroke.
export const FILTER_COMMIT_MS = 300

// A text filter that shows each keystroke at once and commits the value once the typing pauses.
function PausedFilterInput({ id, value, example, onCommit }: { id: string; value: string; example?: string; onCommit: (value: string) => void }) {
  const [draft, setDraft] = useState(value)
  const timer = useRef<number | undefined>(undefined)
  useEffect(() => { setDraft(value) }, [value])
  useEffect(() => () => window.clearTimeout(timer.current), [])
  return <Input id={id} className="h-9" placeholder={example} value={draft} onChange={e => {
    const next = e.target.value
    setDraft(next)
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => onCommit(next), FILTER_COMMIT_MS)
  }} />
}

export function ReviewsIndex() {
  const [params, setParams] = useState<URLSearchParams | null>(null)
  const [items, setItems] = useState<TimelineItem[]>([])
  const [cursor, setCursor] = useState<string | null>(null)
  const [month, setMonth] = useState(new Date().toLocaleDateString('sv-SE', {timeZone:'Asia/Shanghai'}).slice(0,7))
  const [report, setReport] = useState<MonthlyReport>({items:[]})
  const summary = report.items
  const [timelineState, setTimelineState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [monthlyState, setMonthlyState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [moreError, setMoreError] = useState('')
  // Bumped by a retry, so both loaders below run again with the same parameters.
  const [reloadKey, setReloadKey] = useState(0)
  const retry = () => setReloadKey(n => n + 1)
  const [loadingMore, setLoadingMore] = useState(false)
  const timelineGeneration = useRef(0)
  const monthlyGeneration = useRef(0)
  const [prefs, setPrefs] = useState<PreferenceResponse>({ preferences: null, version: 0 })
  const [draft, setDraft] = useState<Record<keyof Preferences, string>>({ horizons: '', metrics: '', topics: '' })
  const [error, setError] = useState('')
  // True while the shown error came from loading the preferences, which a retry can undo.
  const [prefsFailed, setPrefsFailed] = useState(false)
  // What the preference form reads; `again` leaves the address alone, so a retry keeps the filters.
  const loadPreferences = (again: boolean) => {
    if (!again) setParams(new URLSearchParams(window.location.search))
    setPrefsFailed(false)
    reviews.preferences().then(x => { setPrefs(x); const p = x.preferences ?? empty; setDraft({ horizons: p.horizons.join(', '), metrics: p.metrics.join(', '), topics: p.topics.join(', ') }) }).catch(e => { setError(loadErrorZh(e, '加载偏好失败')); setPrefsFailed(true) })
  }
  useEffect(() => { loadPreferences(false) }, [])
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
  }, [params, reloadKey])
  useEffect(() => {
    const current = monthlyGeneration
    const generation = ++current.current
    setMonthlyState('loading')
    reviews.monthly(month).then(x => {
      if (monthlyGeneration.current !== generation) return
      setReport(x); setMonthlyState('ready')
    }).catch(() => { if (monthlyGeneration.current === generation) setMonthlyState('error') })
    return () => { if (current.current === generation) current.current++ }
  }, [month, reloadKey])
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
  const [savedNote, setSavedNote] = useState('')
  const [clearAsking, setClearAsking] = useState<string | null>(null)
  const save = async () => { try { const p = await reviews.save({ horizons: splitList(draft.horizons), metrics: splitList(draft.metrics), topics: splitList(draft.topics) }, prefs.version); setPrefs(p); setError(''); setSavedNote('偏好已保存'); retry() } catch { setError('保存失败，记录可能已变化，请刷新后重试') } }
  const clear = async () => {
    // Clearing removes what the reader saved, so it asks first and names what goes.
    const saved = prefs.preferences
    const savedCount = saved ? [...saved.horizons, ...saved.metrics, ...saved.topics].length : 0
    // What is typed but not saved goes too, so an unsaved draft asks in its own words.
    const draftCount = (['horizons', 'metrics', 'topics'] as const).reduce((n, key) => n + splitList(draft[key]).length, 0)
    // The choice is made in a dialog that states what goes; nothing goes before it is confirmed.
    if (savedCount > 0) { setClearAsking(`清除已保存的 ${savedCount} 项研究偏好？清除后需要重新填写。`); return }
    if (draftCount > 0) { setClearAsking(`清空尚未保存的 ${draftCount} 项？`); return }
    await clearConfirmed() }
  const clearConfirmed = async () => { setClearAsking(null)
    try { const p = await reviews.clear(prefs.version); setPrefs(p); setDraft({ horizons: '', metrics: '', topics: '' }); setError(''); setSavedNote('已清除偏好'); retry() } catch { setError('清除失败，记录可能已变化，请刷新后重试') } }
  // A state that does not read leaves the form in place; only a stated refusal closes it.
  const { workspace } = useWorkspace()
  const writable = workspace?.writable ?? true
  // Whether the timeline's own filters narrowed it, as the address states them.
  const timelineFiltered = TIMELINE_FILTER_KEYS.some(key => params?.get(key))
  return <div className="min-w-0 space-y-6">
    {workspace && !workspace.writable && <ReadOnlyNotice from="reviews" what="复盘偏好不能保存" />}
    {error && (
      <Notice
        tone="error"
        role="alert"
        action={prefsFailed ? <Button type="button" variant="outline" size="sm" onClick={() => { setError(''); loadPreferences(true) }}><RotateCcw className="h-3.5 w-3.5" />重试</Button> : undefined}
      >
        {error}
      </Notice>
    )}
    <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="p-5 pb-4">
        <CardTitle className="flex items-center gap-2 text-base"><History className="h-4 w-4 text-blue-600" />变化时间线</CardTitle>
        <CardDescription>按股票、方案或时间回看判断发生过的变化。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 p-5 pt-0">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {fields.map(([key, label, example]) => <div key={key} className="space-y-1.5">
            <Label htmlFor={`timeline-${key}`} className="text-xs text-muted-foreground">{label}</Label>
            <PausedFilterInput id={`timeline-${key}`} example={example} value={params?.get(key) ?? ''} onCommit={value => update(key, value)} />
          </div>)}
          {dates.map(([key, label]) => <div key={key} className="space-y-1.5">
            <Label className="text-xs text-muted-foreground">{label}</Label>
            <DatePicker aria-label={label} value={params?.get(key) ?? ''} onChange={value => update(key, value)} clearable />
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
          : timelineState === 'error' ? <Notice tone="error" role="alert" action={<Button type="button" variant="outline" size="sm" onClick={retry}><RotateCcw className="h-3.5 w-3.5" />重试</Button>}>加载时间线失败</Notice>
          : items.length === 0
          // A filter that emptied the list, a shelf nothing can reach, and one simply waiting
          // for its first entry read differently; the page notice alone scrolls away.
          ? <EmptyState icon={History} title={timelineFiltered ? '没有符合条件的变化记录。'
            : !writable ? '当前环境不保存个人记录，这里不会出现变化记录。'
            : '还没有变化记录。'} description={timelineFiltered ? '当前的条件把记录都筛掉了。' : undefined} />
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
          <MonthPicker value={month} onChange={(value) => { monthlyGeneration.current++; setMonth(value) }} />
        </div>
      </CardHeader>
      <CardContent className="space-y-3 p-5 pt-0">
        {monthlyState === 'ready' && <MonthlyBreakdown report={report}/>}
        {monthlyState === 'loading' ? <p role="status" className="text-sm text-muted-foreground">正在加载月度摘要…</p>
          : monthlyState === 'error' ? <Notice tone="error" role="alert" action={<Button type="button" variant="outline" size="sm" onClick={retry}><RotateCcw className="h-3.5 w-3.5" />重试</Button>}>加载月度摘要失败</Notice>
          : summary.length === 0
          ? <EmptyState icon={CalendarRange} title="这个月还没有摘要条目。" />
          : <ul className="space-y-2">{summary.map(item => <li key={item.href+item.at} className="rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm break-words">
              <p className="text-slate-700"><Link href={item.href} className="text-blue-700 hover:underline">{item.symbol} · {item.statement}</Link> · 范围：{item.sample_scope.watch_items} 项 · 反例：{item.counter_evidence.join('；') || '暂无'}</p>
              <OutcomeNote item={item} />
            </li>)}</ul>}
      </CardContent>
    </Card>
    <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="p-5 pb-4">
        <CardTitle className="flex items-center gap-2 text-base"><SlidersHorizontal className="h-4 w-4 text-blue-600" />已确认的研究偏好</CardTitle>
        <CardDescription>只保存自己确认的内容，不推断风险承受能力。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 p-5 pt-0">
        {writable ? <div className="grid gap-3 sm:grid-cols-3">
          {([['horizons', '研究期限'], ['metrics', '指标'], ['topics', '关注主题']] as const).map(([key, label]) => <div key={key} className="space-y-1.5">
            <Label htmlFor={`pref-${key}`} className="text-xs text-muted-foreground">{label}（逗号或顿号分隔）</Label>
            <Input id={`pref-${key}`} aria-describedby={splitList(draft[key]).length > 0 ? `pref-${key}-readback` : undefined} className="h-9" value={draft[key]} onChange={e => setDraft({ ...draft, [key]: e.target.value })} />
            {splitList(draft[key]).length > 0 && <p id={`pref-${key}-readback`} className="text-xs text-muted-foreground break-words">将保存为 {splitList(draft[key]).length} 项：{splitList(draft[key]).join(' · ')}</p>}
          </div>)}
        </div> : <dl className="grid gap-3 text-sm sm:grid-cols-3">
          {([['horizons', '研究期限'], ['metrics', '指标'], ['topics', '关注主题']] as const).map(([key, label]) => <div key={key}>
            <dt className="text-xs text-muted-foreground">{label}</dt>
            <dd className="break-words text-slate-800">{(prefs.preferences ?? empty)[key].join(' · ') || '未填写'}</dd>
          </div>)}
        </dl>}
        {writable && <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" onClick={save}>保存偏好</Button>
          <Button type="button" size="sm" variant="outline" id="prefs-clear" onClick={clear} disabled={!prefs.preferences && !draft.horizons && !draft.metrics && !draft.topics}>清除偏好</Button>
        </div>}
        {savedNote && <Notice tone="success" role="status">{savedNote}</Notice>}
        {clearAsking && <ConfirmDialog title="清除研究偏好" triggerId="prefs-clear" confirmLabel={prefs.preferences ? '清除偏好' : '清空未保存的内容'}
          onClose={() => setClearAsking(null)} onConfirm={clearConfirmed}>
          <p>{clearAsking}</p>
        </ConfirmDialog>}
      </CardContent>
    </Card>
  </div>
}
