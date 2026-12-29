'use client'

import { Suspense, useEffect, useState } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { Inbox as InboxIcon, ListTodo, RotateCcw } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { InboxCard } from '@/components/workbench/InboxCard'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Notice } from '@/components/ui/notice'
import { PageSkeleton } from '@/components/ui/skeleton'
import { getInbox, Inbox } from '@/lib/workbench-api'
import { DocumentTitle } from '@/components/layout/DocumentTitle'
import { ReadOnlyNotice } from '@/components/tracking/ReadOnlyNotice'
import { useWorkspace } from '@/components/tracking/Workspace'

export default function InboxPage() {
  return <Suspense fallback={<div className="container max-w-5xl min-w-0 px-4 py-6"><PageSkeleton cards={0} /></div>}><InboxContents /></Suspense>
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
  // A state that does not read leaves the actions in place; only a stated refusal hides them.
  const { workspace } = useWorkspace()
  const writable = workspace?.writable ?? true
  const filtered = (status !== 'open' && status !== 'all') || kind !== ''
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
  return <div className="container max-w-5xl min-w-0 space-y-6 px-4 py-6">
    <DocumentTitle title="待办" /><PageHeader eyebrow="投研" title="待办" description="按状态和类型查看跟踪变化与数据问题。" icon={ListTodo} />
    {workspace && !workspace.writable && <ReadOnlyNotice from="inbox" what="待办的状态不能更改" />}
    <Card className="border-slate-200/80 shadow-sm">
      <CardContent className="flex flex-wrap items-end gap-4 p-4">
        <div className="w-40 space-y-1.5">
          <Label htmlFor="inbox-status">状态</Label>
          <NativeSelect id="inbox-status" value={status} onChange={event => navigate({ status: event.target.value })}><option value="open">待处理</option><option value="snoozed">已暂缓</option><option value="done">已完成</option><option value="all">全部</option></NativeSelect>
        </div>
        <div className="w-44 space-y-1.5">
          <Label htmlFor="inbox-kind">类型</Label>
          <NativeSelect id="inbox-kind" value={kind} onChange={event => navigate({ kind: event.target.value })}><option value="">全部类型</option><option value="review">复查</option><option value="data_problem">数据问题</option><option value="manual_due">人工复查到期</option></NativeSelect>
        </div>
      </CardContent>
    </Card>
    {error && <Notice tone="error" role="alert" action={<Button type="button" variant="outline" size="sm" onClick={() => setRevision(value => value + 1)}><RotateCcw className="h-4 w-4 mr-1.5" aria-hidden />重试</Button>}>{error}</Notice>}
    {!data && !error && <PageSkeleton cards={0} />}
    {data && <>
      <p className="text-sm text-muted-foreground">待处理 {data.counts.open} · 已暂缓 {data.counts.snoozed} · 已完成 {data.counts.done} · 数据问题 {data.counts.data_problems}</p>
      <section className="space-y-3" aria-label="待办列表">
        {data.items.length
          ? data.items.map(item => <InboxCard key={item.id} item={item} writable={writable} onChange={() => setRevision(value => value + 1)} />)
          : <EmptyState icon={InboxIcon} title={filtered ? '没有符合筛选条件的待办。' : '暂时没有待处理的事项。'}
              // A filter that emptied the list offers the way back; an empty inbox does not,
              // and one nothing can reach is stated so instead of promising what will be listed.
              description={filtered ? '当前的状态或类型筛选把待办都筛掉了。'
                : workspace && !workspace.writable ? '当前环境不保存个人记录，这里不会出现待办。'
                : '有新的跟踪变化或数据问题时，会列在这里。'}
              action={filtered ? <Button type="button" variant="outline" size="sm" onClick={() => navigate({ status: 'all', kind: '' })}>清除筛选</Button> : undefined} />}
      </section>
      {data.next_cursor && <div className="flex justify-center"><Button type="button" variant="outline" onClick={() => navigate({ cursor: data.next_cursor ?? undefined })}>下一页</Button></div>}
    </>}
  </div>
}
