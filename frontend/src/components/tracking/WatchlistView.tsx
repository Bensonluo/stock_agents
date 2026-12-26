'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { Eye, Plus, RotateCcw } from 'lucide-react'
import { newKey, request, research, type WatchItem } from '@/lib/research-api'
import { reportHref, researchZh } from '@/lib/research-zh'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Notice } from '@/components/ui/notice'
import { Table, TBody, TD, TH, THead, TR } from '@/components/ui/table'
import { Textarea } from '@/components/ui/textarea'
import { useWorkspace, WorkspaceNotice } from './Workspace'
import { marketZh } from '@/lib/key-vocabulary'

export function WatchlistView() {
  const state = useWorkspace()
  const [items, setItems] = useState<WatchItem[]>([])
  const [status, setStatus] = useState('')
  const [market, setMarket] = useState('CN')
  const [symbol, setSymbol] = useState('')
  const [statement, setStatement] = useState('')
  const [key, setKey] = useState(newKey)
  const [error, setError] = useState('')
  const [listError, setListError] = useState('')
  const [listLoading, setListLoading] = useState(true)
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    if (!state.workspace?.writable) return
    let active = true
    setListLoading(true)
    setListError('')
    research.list(status).then(value => {
      if (!active) return
      if (value) setItems(value)
      else setListError('无法读取关注列表')
    }).catch(() => { if (active) setListError('无法读取关注列表') }).finally(() => { if (active) setListLoading(false) })
    return () => { active = false }
  }, [state.workspace, status, revision])
  const create = async () => {
    if (!symbol.trim()) { setError('请输入股票代码'); return }
    try {
      await request('/research/watch-items', { market, symbol: symbol.trim(), statement: statement.trim() || null, counter_evidence: [], rule: null, idempotency_key: key })
      setSymbol(''); setStatement(''); setKey(newKey()); setError(''); setRevision(v => v + 1)
    } catch (e) { setError(e instanceof Error ? e.message : '创建失败') }
  }
  return <div className="min-w-0 space-y-5">
    <WorkspaceNotice {...state} />
    {state.workspace?.writable && <>
      <Card className="border-slate-200/80 shadow-sm">
        <CardHeader className="flex flex-col gap-3 p-5 pb-4 sm:flex-row sm:items-end sm:justify-between">
          <div className="space-y-1">
            <CardTitle className="text-base">跟踪列表</CardTitle>
            <CardDescription>回看每条理由后续的证据与复查进度。</CardDescription>
          </div>
          <div className="flex items-center gap-2">
            <Label htmlFor="watchlist-status" className="whitespace-nowrap text-xs text-muted-foreground">状态筛选</Label>
            <NativeSelect id="watchlist-status" className="h-9 w-32" value={status} onChange={e => setStatus(e.target.value)}>
              <option value="">全部</option>
              <option value="active">观察中</option>
              <option value="paused">暂停</option>
              <option value="archived">已归档</option>
            </NativeSelect>
          </div>
        </CardHeader>
        <CardContent className="space-y-4 p-5 pt-0">
          {listLoading
            ? <p role="status" className="text-sm text-muted-foreground">正在加载跟踪记录…</p>
            : listError
              ? <Notice tone="error" role="alert" action={<Button type="button" variant="outline" size="sm" onClick={() => setRevision(v => v + 1)}><RotateCcw className="h-3.5 w-3.5" />重试</Button>}>{listError}</Notice>
              : items.length === 0
                ? <EmptyState icon={Eye} title={status ? '当前筛选条件下暂无跟踪记录。' : '暂无跟踪记录，可从空白档案开始。'} />
            : <Table minWidth="min-w-[700px]">
                <THead><TR><TH>代码</TH><TH>市场</TH><TH>状态</TH><TH>最新理由</TH><TH>报告期</TH><TH>上次检查</TH><TH>待复查</TH><TH>报告</TH></TR></THead>
                <TBody>
                  {items.map(item => <TR key={item.id}>
                    <TD><Link className="font-medium text-blue-700 hover:underline" href={`/watchlist/${encodeURIComponent(item.id)}`}>{item.symbol}</Link></TD>
                    <TD>{marketZh(item.market)}</TD>
                    <TD>{researchZh(item.status)}</TD>
                    <TD className="max-w-xs break-words">{item.latest_thesis?.statement ?? '未填写'}</TD>
                    <TD className="whitespace-nowrap">{item.latest_rule?.target_period ?? '未设'}</TD>
                    <TD>{researchZh(item.last_check?.outcome)}</TD>
                    <TD>{item.open_reviews ?? '未提供'}</TD>
                    <TD>{(item.latest_thesis?.source_thread_id || item.source_thread_id) && <Link className="text-blue-700 hover:underline" href={reportHref((item.latest_thesis?.source_thread_id || item.source_thread_id)!)}>查看报告</Link>}</TD>
                  </TR>)}
                </TBody>
              </Table>}
        </CardContent>
      </Card>
      <Card className="border-slate-200/80 shadow-sm">
        <CardHeader className="p-5 pb-4">
          <CardTitle className="flex items-center gap-2 text-base"><Plus className="h-4 w-4 text-blue-600" />新建空白档案</CardTitle>
          <CardDescription>空白档案仅记录代码与理由；如需设置观察条件，请从个股研究报告中创建跟踪。</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 p-5 pt-0">
          <div className="grid gap-4 sm:grid-cols-[160px_minmax(0,1fr)]">
            <div className="space-y-1.5">
              <Label htmlFor="watchlist-market">市场</Label>
              <NativeSelect id="watchlist-market" value={market} onChange={e => setMarket(e.target.value)}>
                <option value="CN">A 股</option>
                <option value="US">美股</option>
                <option value="HK">港股</option>
              </NativeSelect>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="watchlist-symbol">代码</Label>
              <Input id="watchlist-symbol" value={symbol} onChange={e => setSymbol(e.target.value)} placeholder="如 600000" />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="watchlist-statement">理由</Label>
            <Textarea id="watchlist-statement" rows={3} value={statement} onChange={e => setStatement(e.target.value)} placeholder="写下关注它的理由或等待验证的条件。" />
          </div>
          <div className="flex justify-end">
            <Button type="button" onClick={create}><Plus className="mr-1.5 h-4 w-4" />创建档案</Button>
          </div>
        </CardContent>
      </Card>
    </>}
    {state.workspace && !state.workspace.writable && !state.error && <EmptyState
      icon={Eye}
      title="还没有跟踪。"
      description="跟踪用来保存一份报告里的判断理由和观察条件，之后回看证据。"
      action={<Button asChild variant="outline" size="sm"><Link href="/history">查看历史记录</Link></Button>}
    />}
    {error && <Notice tone="error" role="alert">{error}</Notice>}
  </div>
}
