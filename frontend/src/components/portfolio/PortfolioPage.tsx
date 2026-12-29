'use client'

import Link from 'next/link'
import { useCallback, useEffect, useRef, useState } from 'react'
import { PieChart, RotateCcw } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Notice } from '@/components/ui/notice'
import { ReadOnlyNotice } from '@/components/tracking/ReadOnlyNotice'
import { loadErrorZh } from '@/lib/api-error'
import { key, portfolioRequest, type Book, type Position, type Preview, type Risk } from '@/lib/portfolio-api'
import { research } from '@/lib/research-api'
import { kindLabel, percent, reasonZh } from '@/lib/portfolio-zh'
import { RiskLimitsCard } from './RiskLimitsCard'
import { DocumentTitle } from '@/components/layout/DocumentTitle'

const KIND_HINTS: Record<Book['kind'], string> = {
  watchlist: '只记录关注的代码，不设权重。',
  observation: '按权重记录的观察组合，用于风险与压力试算。',
  paper: '来自模拟盘的持仓快照，只读。',
}

// What fills an empty shelf and where the reader starts, since one of the three has no form here.
const KIND_EMPTY: Record<Book['kind'], string> = {
  watchlist: '还没有自选。在研究报告页点「关注这条判断」后，那只股票会出现在这里。',
  observation: '还没有观察组合。在下方填好名称、市场和币种后点「创建」。',
  paper: '还没有模拟持仓。模拟盘里有了账户，它的持仓快照会出现在这里。',
}
// The same shelves where nothing can be added; no form or button is offered.
const KIND_EMPTY_READONLY: Partial<Record<Book['kind'], string>> = {
  watchlist: '当前环境不保存个人记录，这里不会出现自选。',
  observation: '当前环境不保存个人记录，这里不会出现观察组合。',
}

function RiskCard({ title, risk }: { title: string; risk: Risk }) {
  return <section className="min-w-0 space-y-3 rounded-lg border border-slate-200 bg-white p-4">
    <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
    <div className="space-y-1 text-sm text-slate-700">
      <p>现金：{percent(risk.cash)} · 集中度：{risk.concentration}</p>
      <p>最大单股：{percent(risk.largest_single_weight)} · 未分类：{percent(risk.unclassified_share)}</p>
      <p>组合波动：{risk.volatility === null ? '暂无' : percent(risk.volatility)} · 相关性：{risk.correlation === null ? '暂无' : risk.correlation.toFixed(2)}</p>
    </div>
    {risk.risk_unavailable_reason && <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">{reasonZh(risk.risk_unavailable_reason)}</p>}
    {Object.keys(risk.industry_weights).length > 0 && <div className="space-y-1 rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-600">
      {Object.entries(risk.industry_weights).map(([sector, weight]) => <p key={sector}>{sector}：{percent(weight)}</p>)}
    </div>}
    {risk.stress_impacts.length > 0 && <div className="space-y-1 rounded-md bg-rose-50/70 px-3 py-2 text-xs text-rose-800">
      {risk.stress_impacts.map((item, i) => <p key={i}>{item.sector} 压力影响：{percent(item.impact)}</p>)}
    </div>}
    {risk.top_five_holdings.length > 0 && <div className="space-y-1 text-xs text-slate-500">
      {risk.top_five_holdings.map(item => <p key={item.symbol}>{item.symbol}：{percent(item.weight)}</p>)}
    </div>}
  </section>
}

export default function PortfolioPage({ portfolioId, limitId }: { portfolioId?: string | null; limitId?: string | null }) {
  const selection = useRef(0)
  const [loaded, setLoaded] = useState(false)
  const [books, setBooks] = useState<Book[]>([]), [selected, setSelected] = useState<Book | null>(null)
  const [kind, setKind] = useState<Book['kind']>(portfolioId ? 'observation' : 'watchlist'), [name, setName] = useState(''), [market, setMarket] = useState('us'), [currency, setCurrency] = useState('USD')
  const [rows, setRows] = useState<Position[]>([]), [symbol, setSymbol] = useState(''), [weight, setWeight] = useState('0.1'), [funding, setFunding] = useState('cash'), [sector, setSector] = useState(''), [shock, setShock] = useState('-0.1')
  const [preview, setPreview] = useState<Preview | null>(null), [error, setError] = useState('')
  const [fieldErrors, setFieldErrors] = useState<{code:string;field:string}[]>([])
  const [writable, setWritable] = useState<boolean | null>(null)
  async function refresh() { const result = await portfolioRequest<{items:Book[]}>('/portfolios'); setBooks(result.items); setLoaded(true) }
  function failed(e: unknown) { const detail = e as { code?: string; refusals?: {code:string;field:string}[] }; setFieldErrors(detail.refusals || []); setError(detail.code ? reasonZh(detail.code) : detail.refusals ? '' : loadErrorZh(e, '请求失败，请稍后重试。')) }
  useEffect(() => { refresh().catch(failed) }, [])
  // A workspace state that does not read leaves no notice; only a stated refusal is shown.
  useEffect(() => { research.workspace().then(state => setWritable(state?.writable ?? null)).catch(() => setWritable(null)) }, [])
  const choose = useCallback(async (book: Book) => {
    const request = ++selection.current
    try {
      const result = await portfolioRequest<Book>(`/portfolios/${encodeURIComponent(book.id)}`)
      if (request !== selection.current || result.id !== book.id || result.kind !== book.kind) return
      setSelected(result)
      setRows(result.kind === 'observation' ? result.positions || [] : [])
      setPreview(null)
      setError('')
    } catch (e) {
      if (request === selection.current) failed(e)
    }
  }, [])
  const target = books.find(b => b.kind === 'observation' && b.id === portfolioId)
  useEffect(() => {
    if (target && selection.current === 0) void choose(target)
  }, [target, choose])
  async function create() { try { const result = await portfolioRequest<Book>('/portfolios', 'POST', { name, market, currency, expected_version: 0, idempotency_key: key() }); await refresh(); await choose(result) } catch (e) { failed(e) } }
  async function save() { if (!selected) return; try { const result = await portfolioRequest<Book>(`/portfolios/${selected.id}/positions`, 'PUT', { positions: rows, expected_version: selected.version, idempotency_key: key() }); setSelected(result); setFieldErrors([]); setError('') } catch (e) { failed(e) } }
  async function run() { if (!selected) return; try { const result = await portfolioRequest<Preview>(`/portfolios/${selected.id}/scenario`, 'POST', { add: symbol ? { symbol, weight, funding } : null, stress: sector ? [{sector, shock}] : [], window_days: 120, expected_version: selected.version, idempotency_key: key() }); setPreview(result); setFieldErrors(result.refusals); setError('') } catch (e) { failed(e) } }
  async function cancel() { if (preview?.scenario_id) { try { await portfolioRequest(`/scenarios/${preview.scenario_id}?expected_version=1&idempotency_key=${encodeURIComponent(key())}`, 'DELETE'); setPreview(null) } catch (e) { failed(e) } } }
  const errors = (field: string) => fieldErrors.filter(e => e.field === field).map((e, i) => <p role="alert" key={i} className="text-xs font-medium text-red-700">{reasonZh(e.code)}</p>)
  const shelf = books.filter(b => b.kind === kind)
  return <div className="container max-w-5xl min-w-0 space-y-6 px-4 py-6">
    <DocumentTitle title="我的组合" /><PageHeader eyebrow="投研" title="我的组合" description="自选、观察组合与模拟持仓，以及在加入新持仓前试算组合风险的变化。" icon={PieChart} />

    {loaded && (portfolioId || limitId) && !target && <Notice tone="info">
      提醒对应的观察组合已删除或当前不可访问。<Link className="underline" href="/inbox">返回待办</Link>
    </Notice>}
    {writable === false && <ReadOnlyNotice from="portfolio" what="组合不能新建，持仓不能保存" />}

    <div className="flex flex-wrap gap-2" role="group" aria-label="组合类型">
      {(Object.keys(kindLabel) as Book['kind'][]).map(k => <button key={k} type="button" onClick={() => { selection.current++; setKind(k); setSelected(null); setPreview(null) }} aria-pressed={kind === k} className={`rounded-lg border px-4 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 ${kind === k ? 'border-blue-600 bg-blue-50 text-blue-700 shadow-sm' : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:text-slate-900'}`}>{kindLabel[k]}</button>)}
    </div>

    {error && (
      <Notice
        tone="error"
        role="alert"
        // Only the first load leaves nothing to act on, so only it gets the retry.
        action={
          books.length === 0 ? (
<Button type="button" variant="outline" size="sm" onClick={() => { setError(''); setFieldErrors([]); void refresh().catch(failed) }}><RotateCcw className="h-3.5 w-3.5" />重试</Button>
          ) : undefined
        }
      >
        {error}
      </Notice>
    )}

    <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="space-y-1 p-5 pb-4">
        <h2 className="text-base font-semibold text-slate-900">{kindLabel[kind]}</h2>
        <CardDescription>{KIND_HINTS[kind]}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 p-5 pt-0">
        <div className="flex flex-wrap gap-2">
          {shelf.length
            ? shelf.map(book => <Button key={book.id} type="button" size="sm" variant={selected?.id === book.id ? 'default' : 'outline'} onClick={() => choose(book)}>{book.name || kindLabel[book.kind]}</Button>)
            : <p className="text-sm text-muted-foreground">{(writable === false && KIND_EMPTY_READONLY[kind]) || KIND_EMPTY[kind]}</p>}
        </div>
        {kind === 'observation' && writable !== false && <div className="space-y-3 rounded-lg border border-slate-200 bg-slate-50/60 p-4">
          <h3 className="text-sm font-semibold text-slate-900">新建观察组合</h3>
          <div className="grid gap-3 sm:grid-cols-[1fr_120px_120px_auto] sm:items-end">
            <div className="space-y-1.5"><Label htmlFor="portfolio-name">名称</Label><Input id="portfolio-name" value={name} onChange={e => setName(e.target.value)} /></div>
            <div className="space-y-1.5"><Label htmlFor="portfolio-market">市场</Label><Input id="portfolio-market" value={market} onChange={e => setMarket(e.target.value)} /></div>
            <div className="space-y-1.5"><Label htmlFor="portfolio-currency">币种</Label><Input id="portfolio-currency" value={currency} onChange={e => setCurrency(e.target.value)} /></div>
            <Button type="button" onClick={create}>创建</Button>
          </div>
        </div>}
      </CardContent>
    </Card>

    {selected?.kind === 'observation' && <RiskLimitsCard key={selected.id} portfolioId={selected.id} targetLimit={selected.id === target?.id ? limitId : null} />}

    {selected?.kind === 'watchlist' && <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="space-y-1 p-5 pb-3">
        <h2 className="text-base font-semibold text-slate-900">自选（不设权重）</h2>
        <CardDescription>这里只列出关注的股票代码。</CardDescription>
      </CardHeader>
      <CardContent className="p-5 pt-0">
        {selected.symbols?.length
          ? <div className="flex flex-wrap gap-2">{selected.symbols.map(s => <span key={s} className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 font-mono text-xs text-slate-700">{s}</span>)}</div>
          : <p className="text-sm text-muted-foreground">暂无自选代码。</p>}
      </CardContent>
    </Card>}

    {selected?.kind === 'paper' && <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="space-y-1 p-5 pb-3">
        <h2 className="text-base font-semibold text-slate-900">模拟持仓（只读）</h2>
        <CardDescription>模拟盘账户的持仓快照。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 p-5 pt-0">
        <p className="text-sm text-slate-700">现金：{selected.cash} · 币种：{selected.currency || '未记录'}</p>
        <p className="text-xs text-muted-foreground">价格时间未记录；持仓更新时间不代表价格时间。</p>
        <p className="text-sm text-slate-700">未定价：{selected.unpriced?.join('、') || '无'}</p>
        <div className="space-y-2">
          {selected.positions?.map(p => <p key={p.symbol} className="rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-700">{p.symbol} · {p.shares} 股 · 记录价格 {p.last_price || '未记录'} · 持仓更新 {p.updated_at || '未知'}</p>)}
        </div>
      </CardContent>
    </Card>}

    {selected?.kind === 'observation' && <>
      <Card className="border-slate-200/80 shadow-sm">
        <CardHeader className="space-y-1 p-5 pb-3">
          <h2 className="text-base font-semibold text-slate-900">持仓权重</h2>
          <CardDescription>权重为小数（0 到 1），合计不足 1 的部分按现金计。</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 p-5 pt-0">
          {rows.length === 0
            ? <p className="text-sm text-muted-foreground">还没有持仓；点「添加持仓」开始。</p>
            : <div className="space-y-2">{rows.map((row, i) => <div key={i} className="grid gap-2 sm:grid-cols-[1fr_160px_auto] sm:items-end">
              <div className="space-y-1"><Label htmlFor={`position-symbol-${i}`} className="text-xs text-muted-foreground">代码</Label><Input id={`position-symbol-${i}`} value={row.symbol} onChange={e => setRows(rows.map((r, n) => n === i ? {...r, symbol: e.target.value} : r))} /></div>
              <div className="space-y-1"><Label htmlFor={`position-weight-${i}`} className="text-xs text-muted-foreground">权重（小数）</Label><Input id={`position-weight-${i}`} inputMode="decimal" value={row.weight} onChange={e => setRows(rows.map((r, n) => n === i ? {...r, weight: e.target.value} : r))} /></div>
              <Button type="button" size="sm" variant="ghost" className="text-red-600 hover:bg-red-50 hover:text-red-700" onClick={() => setRows(rows.filter((_, n) => n !== i))}>移除</Button>
            </div>)}</div>}
          {errors('positions')}{errors('symbol')}{errors('weight')}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3">
            <p className="text-sm text-muted-foreground">剩余现金：{percent(1 - rows.reduce((sum, row) => sum + (Number(row.weight) || 0), 0))}</p>
            <div className="flex flex-wrap gap-2">
              <Button type="button" size="sm" variant="outline" onClick={() => setRows([...rows, {symbol:'', weight:'0'}])}>添加持仓</Button>
              <Button type="button" size="sm" onClick={save}>保存持仓</Button>
            </div>
          </div>
        </CardContent>
      </Card>

      <Card className="border-slate-200/80 shadow-sm">
        <CardHeader className="space-y-1 p-5 pb-3">
          <h2 className="text-base font-semibold text-slate-900">加入后会怎样</h2>
          <CardDescription>试算加入一只持仓或施加行业冲击前后的风险变化；试算不会保存。</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 p-5 pt-0">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <div className="space-y-1.5"><Label htmlFor="scenario-symbol">代码</Label><Input id="scenario-symbol" value={symbol} onChange={e => setSymbol(e.target.value)} />{errors('symbol')}</div>
            <div className="space-y-1.5"><Label htmlFor="scenario-weight">权重（小数）</Label><Input id="scenario-weight" inputMode="decimal" value={weight} onChange={e => setWeight(e.target.value)} />{errors('weight')}</div>
            <div className="space-y-1.5"><Label htmlFor="scenario-funding">资金来源</Label><NativeSelect id="scenario-funding" value={funding} onChange={e => setFunding(e.target.value)}><option value="cash">现金</option><option value="proportional">按比例缩减持仓</option></NativeSelect></div>
            <div className="space-y-1.5"><Label htmlFor="scenario-sector">行业</Label><Input id="scenario-sector" value={sector} onChange={e => setSector(e.target.value)} /></div>
            <div className="space-y-1.5"><Label htmlFor="scenario-shock">行业冲击（小数）</Label><Input id="scenario-shock" inputMode="decimal" value={shock} onChange={e => setShock(e.target.value)} /></div>
          </div>
          <Button type="button" onClick={run}>试算</Button>
        </CardContent>
      </Card>
    </>}

    {preview?.before && preview.after && <Card className="border-blue-200/80 shadow-sm">
      <CardHeader className="space-y-1 p-5 pb-4">
        <h2 className="text-base font-semibold text-slate-900">试算结果</h2>
        <CardDescription>加入前与加入后的组合风险对照。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 p-5 pt-0">
        <div className="grid gap-3 sm:grid-cols-2"><RiskCard title="加入前" risk={preview.before} /><RiskCard title="加入后" risk={preview.after} /></div>
        <div className="space-y-1 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
          <p>共同有效收益日：{preview.coverage?.common_valid_days} / {preview.coverage?.window_days}</p>
          {preview.coverage?.price_reason && <p>{reasonZh(preview.coverage.price_reason)}</p>}
          {preview.coverage?.missing_prices.map(p => <p key={p.symbol}>缺价 {p.symbol} · 时点 {p.as_of || '未知'} · 权重 {percent(p.weight)}</p>)}
          {preview.coverage?.unclassified.map(p => <p key={p.symbol}>行业未分类 {p.symbol} · {percent(p.weight)}</p>)}
        </div>
        <div className="flex justify-end"><Button type="button" variant="outline" size="sm" onClick={cancel}>撤销</Button></div>
      </CardContent>
    </Card>}
  </div>
}
