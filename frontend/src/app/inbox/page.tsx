'use client'

import { Suspense, useEffect, useState } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { ListTodo } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { InboxCard } from '@/components/workbench/InboxCard'
import { getInbox, Inbox } from '@/lib/workbench-api'

export default function InboxPage() {
  return <Suspense fallback={<p>加载中…</p>}><InboxContents /></Suspense>
}
function InboxContents() {
  const router = useRouter()
  const params = useSearchParams()
  const status = params.get('status') || 'open'
  const kind = params.get('kind') || ''
  const cursor = params.get('cursor') || ''
  const [data, setData] = useState<Inbox | null>(null)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    let active = true
    const query = new URLSearchParams({ status, limit: '20' })
    if (kind) query.set('kind', kind)
    if (cursor) query.set('cursor', cursor)
    setData(null)
    setError('')
    getInbox(query.toString()).then(value => { if (active) setData(value) }).catch(() => { if (active) setError('待办加载失败，请稍后重试。') })
    return () => { active = false }
  }, [status, kind, cursor, revision])
  function navigate(next: { status?: string; kind?: string; cursor?: string }) {
    const query = new URLSearchParams()
    const selectedStatus = next.status ?? status
    const selectedKind = next.kind ?? kind
    if (selectedStatus !== 'open') query.set('status', selectedStatus)
    if (selectedKind) query.set('kind', selectedKind)
    if (next.cursor) query.set('cursor', next.cursor)
    router.push(`/inbox${query.size ? `?${query}` : ''}`)
  }
  return <main className="mx-auto w-full max-w-5xl min-w-0 space-y-6 px-4 py-8">
    <PageHeader eyebrow="投研" title="待办" description="按状态和类型查看跟踪变化与数据问题。" icon={ListTodo} />
    <div className="flex flex-wrap gap-4">
      <label>状态 <select className="rounded border p-2" value={status} onChange={event => navigate({ status: event.target.value })}><option value="open">待处理</option><option value="snoozed">已暂缓</option><option value="done">已完成</option><option value="all">全部</option></select></label>
      <label>类型 <select className="rounded border p-2" value={kind} onChange={event => navigate({ kind: event.target.value })}><option value="">全部类型</option><option value="review">复查</option><option value="data_problem">数据问题</option><option value="manual_due">人工复查到期</option></select></label>
    </div>
    {error && <p role="alert">{error}</p>}
    {!data && !error && <p>加载中…</p>}
    {data && <><p>待处理 {data.counts.open} · 已暂缓 {data.counts.snoozed} · 已完成 {data.counts.done} · 数据问题 {data.counts.data_problems}</p>
      <section className="space-y-3" aria-label="待办列表">{data.items.length ? data.items.map(item => <InboxCard key={item.id} item={item} onChange={() => setRevision(value => value + 1)} />) : <p>没有符合筛选条件的待办。</p>}</section>
      {data.next_cursor && <button className="rounded border px-4 py-2 focus-visible:outline focus-visible:outline-2" onClick={() => navigate({ cursor: data.next_cursor ?? undefined })}>下一页</button>}
    </>}
  </main>
}
