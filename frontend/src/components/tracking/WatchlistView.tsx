'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { newKey, request, research, type WatchItem } from '@/lib/research-api'
import { reportHref, researchZh } from '@/lib/research-zh'
import { useWorkspace, WorkspaceNotice } from './Workspace'

export function WatchlistView() {
  const state = useWorkspace()
  const [items, setItems] = useState<WatchItem[]>([])
  const [status, setStatus] = useState('')
  const [market, setMarket] = useState('CN')
  const [symbol, setSymbol] = useState('')
  const [statement, setStatement] = useState('')
  const [key, setKey] = useState(newKey)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    if (!state.workspace?.writable) return
    research.list(status).then(value => { if (value) setItems(value); else setError('无法读取关注列表') }).catch(() => setError('无法读取关注列表'))
  }, [state.workspace, status, revision])
  const create = async () => {
    if (!symbol.trim()) { setError('请输入股票代码'); return }
    try {
      await request('/research/watch-items', { market, symbol: symbol.trim(), statement: statement.trim() || null, counter_evidence: [], rule: null, idempotency_key: key })
      setSymbol(''); setStatement(''); setKey(newKey()); setError(''); setRevision(v => v + 1)
    } catch (e) { setError(e instanceof Error ? e.message : '创建失败') }
  }
  return <div className="min-w-0 space-y-4">
    <WorkspaceNotice {...state} />
    {state.workspace?.writable && <>
      <label>状态筛选 <select value={status} onChange={e => setStatus(e.target.value)}><option value="">全部</option><option value="active">观察中</option><option value="paused">暂停</option><option value="archived">已归档</option></select></label>
      {items.length === 0 ? <p>暂无跟踪记录，可从空白档案开始。</p> : <div className="max-w-full overflow-x-auto"><table className="w-full min-w-[700px] text-left"><thead><tr><th>代码</th><th>市场</th><th>状态</th><th>最新理由</th><th>报告期</th><th>上次检查</th><th>待复查</th><th>报告</th></tr></thead><tbody>{items.map(item => <tr key={item.id}><td><Link className="text-blue-700 underline" href={`/watchlist/${encodeURIComponent(item.id)}`}>{item.symbol}</Link></td><td>{item.market}</td><td>{researchZh(item.status)}</td><td>{item.latest_thesis?.statement ?? '未填写'}</td><td>{item.latest_rule?.target_period ?? '未设'}</td><td>{researchZh(item.last_check?.outcome)}</td><td>{item.open_reviews ?? '未提供'}</td><td>{(item.latest_thesis?.source_thread_id || item.source_thread_id) && <Link href={reportHref((item.latest_thesis?.source_thread_id || item.source_thread_id)!)}>查看报告</Link>}</td></tr>)}</tbody></table></div>}
      <section className="space-y-2"><h2>新建空白档案</h2><label>市场 <select value={market} onChange={e => setMarket(e.target.value)}><option value="CN">A 股</option><option value="US">美股</option><option value="HK">港股</option></select></label><label className="block">代码 <input className="border" value={symbol} onChange={e => setSymbol(e.target.value)} /></label><label className="block">理由 <textarea className="block w-full border" value={statement} onChange={e => setStatement(e.target.value)} /></label><button onClick={create} className="rounded bg-blue-700 px-3 py-2 text-white">创建档案</button></section>
    </>}
    {error && <p role="alert">{error}</p>}
  </div>
}
