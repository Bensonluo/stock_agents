'use client'

import Link from 'next/link'
import { Suspense, useEffect, useState } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { LayoutDashboard } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { InboxCard } from '@/components/workbench/InboxCard'
import { getWorkbench, Workbench } from '@/lib/workbench-api'

export default function HomePage() {
  return <Suspense fallback={<p>加载中…</p>}><WorkbenchHome /></Suspense>
}

function WorkbenchHome() {
  const params = useSearchParams()
  const router = useRouter()
  const query = params.toString()
  const forwarding = params.has('symbols') || params.has('symbol')
  const [data, setData] = useState<Workbench | null>(null)
  const [error, setError] = useState('')
  const [symbol, setSymbol] = useState('')
  useEffect(() => {
    if (forwarding) { router.replace(`/research?${query}`); return }
    let active = true
    getWorkbench().then(value => { if (active) setData(value) }).catch(() => { if (active) setError('工作台加载失败，请稍后重试。') })
    return () => { active = false }
  }, [forwarding, query, router])
  if (forwarding) return <p>正在打开预填的研究表单…</p>
  return <main className="mx-auto w-full max-w-5xl min-w-0 space-y-6 px-4 py-8">
    <PageHeader eyebrow="投研" title="工作台" description="查看跟踪变化，继续个股研究。" icon={LayoutDashboard} />
    {error && <p role="alert">{error}</p>}
    {!data && !error && <p>加载中…</p>}
    {data && <>
      {!data.workspace.writable && <p role="status">共享模式下，个人记录不可用；切换到单人本地模式后可使用跟踪。</p>}
      {data.workspace.writable && !data.empty && <>
        <section className="space-y-3"><h2 className="text-xl font-semibold">跟踪概况</h2>
          <p>上次成功检查：{data.tracking.last_successful_check_at ?? '尚无'}</p>
          <p>已检查 {data.tracking.checked}/{data.tracking.total}{data.tracking.total > data.tracking.checked ? `，${data.tracking.total - data.tracking.checked} 项待补查` : ''}</p>
          <h2 className="text-xl font-semibold">待复查</h2>
          {data.first_screen.todos.length ? data.first_screen.todos.slice(0, 5).map(item => <InboxCard key={item.id} item={item} />) : <p>暂无待复查变化。</p>}
          <Link className="text-blue-700 underline focus-visible:outline focus-visible:outline-2" href="/inbox">查看全部待办</Link>
          <p>数据问题：{data.first_screen.data_problems.count} 项{data.first_screen.data_problems.earliest && <> · <Link className="text-blue-700 underline focus-visible:outline focus-visible:outline-2" href="/inbox?kind=data_problem">最早：{data.first_screen.data_problems.earliest.title}</Link></>}</p>
        </section>
      </>}
      <section className="space-y-3"><h2 className="text-xl font-semibold">个股研究</h2>
        <form className="flex flex-wrap items-end gap-2" onSubmit={event => { event.preventDefault(); router.push(symbol.trim() ? `/research?symbols=${encodeURIComponent(symbol.trim())}` : '/research') }}>
          <label>股票代码 <input className="block max-w-full rounded border p-2 focus-visible:outline focus-visible:outline-2" value={symbol} onChange={event => setSymbol(event.target.value)} /></label>
          <button className="rounded bg-blue-700 px-4 py-2 text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2" type="submit">开始研究</button>
        </form>
        {data.workspace.writable && data.recent.watch_items.length > 0 && <p>关注的股票： {data.recent.watch_items.map(item => <Link key={item.id} className="mr-3 text-blue-700 underline focus-visible:outline focus-visible:outline-2" href={`/research?symbols=${encodeURIComponent(item.symbol)}`}>{item.symbol}</Link>)}</p>}
      </section>
      {(data.empty || !data.workspace.writable) && <section className="space-y-2"><h2 className="text-xl font-semibold">示例问题</h2><ul className="list-disc pl-5">{data.examples.questions.map(question => <li key={question}>{question}</li>)}</ul><p>虚构数据 · {data.examples.fictional_example.symbol} · {data.examples.fictional_example.title} · {data.examples.fictional_example.note}</p></section>}
      {data.workspace.writable && !data.empty && <section className="space-y-2"><h2 className="text-xl font-semibold">近期研究</h2>{data.recent.reports.length === 0 ? <p>暂无近期研究。</p> : <ul>{data.recent.reports.map(report => <li key={report.thread_id}><Link className="text-blue-700 underline focus-visible:outline focus-visible:outline-2" href={`/result?thread_id=${encodeURIComponent(report.thread_id)}`}>{report.symbol} · {report.action} · {report.created_at}</Link></li>)}</ul>}</section>}
    </>}
  </main>
}
