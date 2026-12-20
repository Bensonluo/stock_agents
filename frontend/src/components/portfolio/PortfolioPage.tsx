'use client'

import { useEffect, useState } from 'react'
import { key, portfolioRequest, type Book, type Position, type Preview, type Risk } from '@/lib/portfolio-api'
import { kindLabel, percent, reasonZh } from '@/lib/portfolio-zh'
import { RiskLimitsCard } from './RiskLimitsCard'

function RiskCard({ title, risk }: { title: string; risk: Risk }) {
  return <section className="min-w-0 rounded border p-4"><h3>{title}</h3>
    <p>现金：{percent(risk.cash)} · 集中度：{risk.concentration}</p>
    <p>最大单股：{percent(risk.largest_single_weight)} · 未分类：{percent(risk.unclassified_share)}</p>
    <p>组合波动：{risk.volatility === null ? '暂无' : percent(risk.volatility)} · 相关性：{risk.correlation === null ? '暂无' : risk.correlation.toFixed(2)}</p>
    {risk.risk_unavailable_reason && <p>{reasonZh(risk.risk_unavailable_reason)}</p>}
    {Object.entries(risk.industry_weights).map(([sector, weight]) => <p key={sector}>{sector}：{percent(weight)}</p>)}
    {risk.stress_impacts.map((item, i) => <p key={i}>{item.sector} 压力影响：{percent(item.impact)}</p>)}
    {risk.top_five_holdings.map(item => <p key={item.symbol}>{item.symbol}：{percent(item.weight)}</p>)}
  </section>
}

export default function PortfolioPage() {
  const [books, setBooks] = useState<Book[]>([]), [selected, setSelected] = useState<Book | null>(null)
  const [kind, setKind] = useState<Book['kind']>('watchlist'), [name, setName] = useState(''), [market, setMarket] = useState('us'), [currency, setCurrency] = useState('USD')
  const [rows, setRows] = useState<Position[]>([]), [symbol, setSymbol] = useState(''), [weight, setWeight] = useState('0.1'), [funding, setFunding] = useState('cash'), [sector, setSector] = useState(''), [shock, setShock] = useState('-0.1')
  const [preview, setPreview] = useState<Preview | null>(null), [error, setError] = useState('')
  const [fieldErrors, setFieldErrors] = useState<{code:string;field:string}[]>([])
  async function refresh() { const result = await portfolioRequest<{items:Book[]}>('/portfolios'); setBooks(result.items) }
  function failed(e: unknown) { const detail = e as { code?: string; refusals?: {code:string;field:string}[] }; setFieldErrors(detail.refusals || []); setError(detail.code ? reasonZh(detail.code) : detail.refusals ? '' : '请求失败，请稍后重试。') }
  useEffect(() => { refresh().catch(failed) }, [])
  async function choose(book: Book) { try { const result = await portfolioRequest<Book>(`/portfolios/${encodeURIComponent(book.id)}`); setSelected(result); setRows(result.kind === 'observation' ? result.positions || [] : []); setPreview(null) } catch (e) { failed(e) } }
  async function create() { try { const result = await portfolioRequest<Book>('/portfolios', 'POST', { name, market, currency, expected_version: 0, idempotency_key: key() }); await refresh(); await choose(result) } catch (e) { failed(e) } }
  async function save() { if (!selected) return; try { const result = await portfolioRequest<Book>(`/portfolios/${selected.id}/positions`, 'PUT', { positions: rows, expected_version: selected.version, idempotency_key: key() }); setSelected(result); setFieldErrors([]); setError('') } catch (e) { failed(e) } }
  async function run() { if (!selected) return; try { const result = await portfolioRequest<Preview>(`/portfolios/${selected.id}/scenario`, 'POST', { add: symbol ? { symbol, weight, funding } : null, stress: sector ? [{sector, shock}] : [], window_days: 120, expected_version: selected.version, idempotency_key: key() }); setPreview(result); setFieldErrors(result.refusals); setError('') } catch (e) { failed(e) } }
  async function cancel() { if (preview?.scenario_id) { try { await portfolioRequest(`/scenarios/${preview.scenario_id}?expected_version=1&idempotency_key=${encodeURIComponent(key())}`, 'DELETE'); setPreview(null) } catch (e) { failed(e) } } }
  const errors = (field: string) => fieldErrors.filter(e => e.field === field).map((e, i) => <p role="alert" key={i}>{reasonZh(e.code)}</p>)
  return <main className="mx-auto w-full max-w-5xl min-w-0 space-y-4 p-4"><h1 className="text-2xl font-bold">我的组合</h1>
    <nav className="flex flex-wrap gap-2">{(Object.keys(kindLabel) as Book['kind'][]).map(k => <button key={k} onClick={() => { setKind(k); setSelected(null); setPreview(null) }} aria-pressed={kind === k}>{kindLabel[k]}</button>)}</nav>
    {error && <p role="alert">{error}</p>}
    <div className="flex flex-wrap gap-2">{books.filter(b => b.kind === kind).map(book => <button key={book.id} onClick={() => choose(book)}>{book.name || kindLabel[book.kind]}</button>)}</div>
    {kind === 'observation' && <section className="space-y-2"><h2>新建观察组合</h2><label>名称 <input className="max-w-full border" value={name} onChange={e => setName(e.target.value)} /></label><label>市场 <input className="max-w-full border" value={market} onChange={e => setMarket(e.target.value)} /></label><label>币种 <input className="max-w-full border" value={currency} onChange={e => setCurrency(e.target.value)} /></label><button onClick={create}>创建</button></section>}
    {selected?.kind === 'observation' && <RiskLimitsCard portfolioId={selected.id} />}
    {selected?.kind === 'watchlist' && <section><h2>自选（不设权重）</h2>{selected.symbols?.map(s => <p key={s}>{s}</p>)}</section>}
    {selected?.kind === 'paper' && <section><h2>模拟持仓（只读）</h2><p>现金：{selected.cash} · 币种：{selected.currency || '未记录'}</p><p>价格时间未记录；持仓更新时间不代表价格时间。</p><p>未定价：{selected.unpriced?.join('、') || '无'}</p>{selected.positions?.map(p => <p key={p.symbol}>{p.symbol} · {p.shares} 股 · 记录价格 {p.last_price || '未记录'} · 持仓更新 {p.updated_at || '未知'}</p>)}</section>}
    {selected?.kind === 'observation' && <><section className="space-y-2"><h2>持仓权重</h2>{rows.map((row, i) => <div key={i} className="flex flex-wrap gap-2"><label>代码 <input className="w-28 border" value={row.symbol} onChange={e => setRows(rows.map((r, n) => n === i ? {...r, symbol: e.target.value} : r))} /></label><label>权重（小数） <input className="w-24 border" value={row.weight} onChange={e => setRows(rows.map((r, n) => n === i ? {...r, weight: e.target.value} : r))} /></label><button onClick={() => setRows(rows.filter((_, n) => n !== i))}>移除</button></div>)}{errors('positions')}{errors('symbol')}{errors('weight')}<p>剩余现金：{percent(1 - rows.reduce((sum, row) => sum + (Number(row.weight) || 0), 0))}</p><button onClick={() => setRows([...rows, {symbol:'', weight:'0'}])}>添加持仓</button> <button onClick={save}>保存持仓</button></section>
    <section className="space-y-2"><h2>加入后会怎样</h2><label>代码 <input className="w-28 border" value={symbol} onChange={e => setSymbol(e.target.value)} /></label>{errors('symbol')}<label>权重（小数） <input className="w-24 border" value={weight} onChange={e => setWeight(e.target.value)} /></label>{errors('weight')}<label>资金来源 <select value={funding} onChange={e => setFunding(e.target.value)}><option value="cash">现金</option><option value="proportional">按比例缩减持仓</option></select></label><label>行业 <input className="w-28 border" value={sector} onChange={e => setSector(e.target.value)} /></label><label>行业冲击（小数） <input className="w-24 border" value={shock} onChange={e => setShock(e.target.value)} /></label><button onClick={run}>试算</button></section></>}
    {preview?.before && preview.after && <section className="space-y-2"><h2>试算结果</h2><div className="grid gap-2 sm:grid-cols-2"><RiskCard title="加入前" risk={preview.before} /><RiskCard title="加入后" risk={preview.after} /></div><p>共同有效收益日：{preview.coverage?.common_valid_days} / {preview.coverage?.window_days}</p>{preview.coverage?.price_reason && <p>{reasonZh(preview.coverage.price_reason)}</p>}{preview.coverage?.missing_prices.map(p => <p key={p.symbol}>缺价 {p.symbol} · 时点 {p.as_of || '未知'} · 权重 {percent(p.weight)}</p>)}{preview.coverage?.unclassified.map(p => <p key={p.symbol}>行业未分类 {p.symbol} · {percent(p.weight)}</p>)}<button onClick={cancel}>撤销</button></section>}
  </main>
}
