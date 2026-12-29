'use client'

import Link from 'next/link'
import { Suspense, useEffect, useState } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { ArrowRight, CalendarClock, CheckCircle2, LayoutDashboard, Lightbulb, LineChart, ListTodo, Loader2, RotateCcw, Search } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { InboxCard } from '@/components/workbench/InboxCard'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Notice } from '@/components/ui/notice'
import { Progress } from '@/components/ui/progress'
import { ReadOnlyNotice } from '@/components/tracking/ReadOnlyNotice'
import { PageSkeleton } from '@/components/ui/skeleton'
import { getWorkbench, type InboxItem, type Workbench } from '@/lib/workbench-api'
import { actionZh } from '@/lib/key-vocabulary'
import { CaseIntro } from '@/components/demo/CaseIntro'
import { DocumentTitle } from '@/components/layout/DocumentTitle'

export default function HomePage() {
  return <Suspense fallback={<div className="container max-w-6xl min-w-0 px-4 py-6"><PageSkeleton /></div>}><WorkbenchHome /></Suspense>
}

function LoadingLine({ text }: { text: string }) {
  return <p className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" aria-hidden />{text}</p>
}

type Digest = {
  last_success: string | null; start: string; as_of: string; updates: number; handled: number; pending: number
  items: (InboxItem & {reason?: string})[]; failed: number; next_check: string | null; schedule_enabled: boolean
}
function localTime(value?: string | null) {
  if (!value || !Number.isFinite(Date.parse(value))) return '尚无'
  return new Date(value).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'})
}
function WorkbenchHome() {
  const params = useSearchParams()
  const router = useRouter()
  const query = params.toString()
  const forwarding = params.has('symbols') || params.has('symbol')
  const [data, setData] = useState<(Workbench & {digest?: Digest | null}) | null>(null)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  const [symbol, setSymbol] = useState('')
  // Only restore a draft from this exact browser history entry. A fresh visit starts blank.
  useEffect(() => {
    const saved = window.history.state?.homeResearchSymbols
    if (typeof saved === 'string') setSymbol(saved)
  }, [])
  function updateSymbols(value: string) {
    setSymbol(value)
    window.history.replaceState({...window.history.state, homeResearchSymbols: value}, '')
  }
  useEffect(() => {
    if (forwarding) { router.replace(`/research?${query}`); return }
    let active = true
    getWorkbench().then(value => { if (active) setData(value) }).catch(() => { if (active) setError('工作台加载失败，请稍后重试。') })
    return () => { active = false }
  }, [forwarding, query, router, revision])
  const digest = data?.digest
  const items = digest?.items ?? data?.first_screen.todos.slice(0, 3) ?? []
  const intro = !data || data.empty || !data.workspace.writable
  const questions = data?.examples.questions ?? ['这家公司的主要风险是什么？', '收入增长来自哪里？', '哪些条件值得复查？']
  if (forwarding) return <div className="container max-w-6xl px-4 py-10"><LoadingLine text="正在打开预填的研究表单…" /></div>
  return <div className="container max-w-6xl min-w-0 space-y-6 px-4 py-6">
    <DocumentTitle title="工作台" /><PageHeader eyebrow="投研" title="工作台" description={data && !data.workspace.writable ? '开始个股研究，回看报告，再做个股回测。' : '查看跟踪变化，继续个股研究。'} icon={LayoutDashboard} />
    {error && <Notice tone="error" role="alert" action={<Button type="button" variant="outline" size="sm" onClick={() => { setError(''); setRevision(value => value + 1) }}><RotateCcw className="h-4 w-4 mr-1.5" aria-hidden />重试</Button>}>{error}</Notice>}
    {intro && <CaseIntro />}
    <div className="space-y-6">
      {data?.workspace.writable && !data.empty && <>
        <section aria-label="跟踪概况" className="grid grid-cols-2 gap-2 sm:grid-cols-3 sm:gap-4">
          <Card className="border-slate-200/80 shadow-sm">
            <CardContent className="flex items-center gap-2 p-3 sm:gap-3 sm:p-4">
              <span className="hidden h-9 w-9 shrink-0 sm:flex items-center justify-center rounded-lg bg-slate-100 text-slate-600"><CalendarClock className="h-4 w-4" aria-hidden /></span>
              <div className="min-w-0">
                <p className="text-xs text-muted-foreground">上次成功检查</p>
                <p className="truncate text-sm font-semibold text-slate-900">{localTime(digest ? digest.last_success : data.tracking.last_successful_check_at)}</p>
              </div>
            </CardContent>
          </Card>
          <Card className="col-span-2 row-start-2 border-slate-200/80 shadow-sm sm:col-span-1 sm:row-auto">
            <CardContent className="space-y-2 p-3 sm:p-4">
              <p className="text-xs text-muted-foreground">检查进度</p>
              <p className="text-sm font-semibold text-slate-900">已检查 {data.tracking.checked}/{data.tracking.total}{data.tracking.total > data.tracking.checked ? `，${data.tracking.total - data.tracking.checked} 项待补查` : ''}</p>
              <Progress value={data.tracking.total ? (data.tracking.checked / data.tracking.total) * 100 : 0} className="h-1.5" aria-hidden />
            </CardContent>
          </Card>
          <Card className="border-slate-200/80 shadow-sm">
            <CardContent className="flex items-center gap-2 p-3 sm:gap-3 sm:p-4">
              <span className="hidden h-9 w-9 shrink-0 sm:flex items-center justify-center rounded-lg bg-blue-50 text-blue-600"><LineChart className="h-4 w-4" aria-hidden /></span>
              <div>
                <p className="text-xs text-muted-foreground">关注标的</p>
                <p className="text-sm font-semibold text-slate-900">{data.tracking.count} 只</p>
              </div>
            </CardContent>
          </Card>
        </section>

        <Card className="border-slate-200/80 shadow-sm">
          <CardHeader className="flex flex-row items-center justify-between gap-3 space-y-0 p-5 pb-4">
            <div className="space-y-1">
              <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900"><ListTodo className="h-4 w-4 text-blue-600" aria-hidden />待复查</h2>
              <CardDescription>{digest ? <>本周新增 {digest.updates} 项，已处理 {digest.handled} 项。<br />{localTime(digest.start)} 至 {localTime(digest.as_of)} · 北京时间</> : '按优先级显示前 3 项，缺少的资料单独列出。'}</CardDescription>
            </div>
            <Badge variant="secondary">{digest?.pending ?? items.length} 项</Badge>
          </CardHeader>
          <CardContent className="space-y-3 p-5 pt-0">
            {digest && <p className="text-xs text-slate-600">{digest.failed > 0 && <span className="font-semibold text-amber-800">{digest.failed} 项检查失败，请补查。 </span>}{digest.schedule_enabled ? '下次检查 ' + localTime(digest.next_check) : '自动检查未开启，可在跟踪详情手动补查。'}</p>}
            {items.length
              ? items.map(item => <div key={item.id}>
                  {'reason' in item && typeof item.reason === 'string' && <p className="mb-1 text-sm text-slate-600">原判断 · {item.reason}</p>}
                  <InboxCard item={item} />
                </div>)
              : <EmptyState icon={CheckCircle2} title="暂无待复查变化。" description="新的披露或数据变化出现后会列在这里。" />}
            <div className="flex justify-end">
              <Button asChild variant="outline" size="sm">
                <Link href="/inbox">查看全部待办<ArrowRight className="ml-1.5 h-4 w-4" aria-hidden /></Link>
              </Button>
            </div>
            <p className="border-t border-slate-100 pt-3 text-sm text-muted-foreground">数据问题：{data.first_screen.data_problems.count} 项{data.first_screen.data_problems.earliest && <> · <Link className="font-medium text-blue-700 underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2" href="/inbox?kind=data_problem">最早：{data.first_screen.data_problems.earliest.title}</Link></>}</p>
          </CardContent>
        </Card>
      </>}

      <Card className="border-slate-200/80 shadow-sm">
        <CardHeader className="space-y-1 p-5 pb-4">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900"><LineChart className="h-4 w-4 text-blue-600" aria-hidden />个股研究</h2>
          <CardDescription>填写代码后会带入研究表单，也可以留空。{data?.workspace.writable ? '提交后可从历史记录回看报告。' : '公开体验下，新报告仅当前会话可见。'}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 p-5 pt-0">
          <form className="flex flex-wrap items-end gap-2" onSubmit={event => { event.preventDefault(); router.push(symbol.trim() ? `/research?symbols=${encodeURIComponent(symbol.trim())}` : '/research') }}>
            <div className="min-w-[200px] flex-1 space-y-1.5">
              <Label htmlFor="home-symbol">股票代码</Label>
              <Input id="home-symbol" placeholder="如 AAPL、600519、00700" value={symbol} onChange={event => updateSymbols(event.target.value)} />
            </div>
            <Button type="submit" className="shadow-sm shadow-blue-600/20"><Search className="mr-2 h-4 w-4" aria-hidden />填写研究问题</Button>
          </form>
          {data?.workspace.writable && data.recent.watch_items.length > 0 && <div className="flex flex-wrap items-center gap-2 text-sm"><span className="text-muted-foreground">关注的股票：</span>{data.recent.watch_items.map(item => <Link key={item.id} className="rounded-full border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 transition-colors hover:border-blue-300 hover:text-blue-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2" href={`/research?symbols=${encodeURIComponent(item.symbol)}`}>{item.symbol}</Link>)}</div>}
        </CardContent>
      </Card>

      {/* Stated under the research card: the page opens on what a reader can do here. */}
      {data && !data.workspace.writable && <ReadOnlyNotice what="跟踪不能新增" />}
      {intro && <Card className="border-slate-200/80 shadow-sm">
        <CardHeader className="space-y-1 p-5 pb-4">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900"><Lightbulb className="h-4 w-4 text-amber-500" aria-hidden />示例问题</h2>
          <CardDescription>选择问题时会保留上面填写的代码，确认后才开始研究。</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 p-5 pt-0">
          {/* Each question opens the research form with it filled in; the stock is the reader's to name. */}
          <ul className="flex flex-wrap gap-2 text-sm text-slate-700">{questions.map(question => <li key={question}><Link className="inline-block rounded-full border border-slate-200 bg-white px-3 py-1.5 font-medium text-slate-700 transition-colors hover:border-blue-300 hover:text-blue-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2" href={`/research?q=${encodeURIComponent(question)}${symbol.trim() ? '&symbols=' + encodeURIComponent(symbol.trim()) : ''}`}>{question}</Link></li>)}</ul>
          {data && <p className="text-xs text-muted-foreground">{data.examples.fictional_example.title} · {data.examples.fictional_example.note}</p>}
        </CardContent>
      </Card>}

      {data?.workspace.writable && !data.empty && <Card className="border-slate-200/80 shadow-sm">
        <CardHeader className="space-y-1 p-5 pb-4">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900"><LineChart className="h-4 w-4 text-blue-600" aria-hidden />近期研究</h2>
          <CardDescription>已关联跟踪的个股研究报告。</CardDescription>
        </CardHeader>
        <CardContent className="p-5 pt-0">
          {data.recent.reports.length === 0
            ? <EmptyState title="暂无近期研究。" description="完成一次个股研究后，报告会列在这里。" action={<Link href="/research" className="text-sm font-medium text-blue-700 underline underline-offset-4">去个股研究</Link>} />
            : <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white">{data.recent.reports.map(report => <li key={report.thread_id} className="px-3 py-2.5 text-sm"><Link className="font-medium text-blue-700 underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2" href={`/result?thread_id=${encodeURIComponent(report.thread_id)}`}>{report.symbol} · {actionZh(report.action)} · {localTime(report.created_at)}</Link></li>)}</ul>}
        </CardContent>
      </Card>}
    </div>
  </div>
}
