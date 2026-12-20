'use client'

import { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import { kindNames, risk, type Reading, type RiskLimit, type SharedRisk } from '@/lib/risk-api'
import { percent } from '@/lib/portfolio-zh'

const metricNames: Record<string, string> = { max_single_weight: '最大单股权重', sector_weight: '行业权重', unclassified_share: '未分类占比' }
export function RiskLimitsCard({ portfolioId }: { portfolioId: string }) {
  const [shared, setShared] = useState<SharedRisk[]>([]), [limits, setLimits] = useState<RiskLimit[]>([]), [readings, setReadings] = useState<Reading[]>([])
  const [metric, setMetric] = useState('max_single_weight'), [scope, setScope] = useState(''), [threshold, setThreshold] = useState('0.2'), [error, setError] = useState('')
  const load = useCallback(async () => { const [a, b] = await Promise.all([risk.shared(portfolioId), risk.limits(portfolioId)]); setShared(a.items); setLimits(b.items) }, [portfolioId])
  useEffect(() => { setReadings([]); load().catch(() => setError('无法读取组合风险')) }, [load])
  async function act(fn: () => Promise<unknown>) { try { await fn(); await load(); setError('') } catch { setError('操作失败，请检查输入或刷新后重试') } }
    return <section className="space-y-2"><h2>共同风险</h2>{shared.length === 0 && <p>暂无已确认的共同风险</p>}{shared.map(item => <div key={`${item.kind}:${item.tag}`}><p>{item.label} · {kindNames[item.kind]} · {percent(item.total_weight)}</p><details><summary>点开查看原话</summary>{item.positions.map(position => <div key={position.symbol}><p>{position.symbol} · {percent(position.weight)}</p>{position.theses.map(thesis => <p key={thesis.id}><Link href={`/watchlist/${encodeURIComponent(thesis.watch_item_id)}`}>{thesis.statement}</Link></p>)}</div>)}</details></div>)}
    <h2>风险上限与提醒</h2><p>行情未接入时无法确认恢复；权重来自观察组合。</p><label>指标 <select value={metric} onChange={e => setMetric(e.target.value)}>{Object.entries(metricNames).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></label>{metric === 'sector_weight' && <label>行业 <input className="border" value={scope} onChange={e => setScope(e.target.value)} /></label>}<label>上限（小数） <input className="border" value={threshold} onChange={e => setThreshold(e.target.value)} /></label><button onClick={() => act(() => risk.create({portfolio_id: portfolioId, metric, scope: metric === 'sector_weight' ? scope : null, threshold, expected_version: 0}))}>添加上限</button><button onClick={() => act(async () => setReadings((await risk.evaluate(portfolioId)).items))}>检查上限</button>
    {limits.map(item => { const reading = readings.find(r => r.limit_id === item.id); return <div key={item.id}><p>{metricNames[item.metric]} {item.scope} · 上限 {percent(item.threshold)} · 当前 {reading ? percent(reading.value) : '未检查'} {reading?.breached ? '· 越界' : ''}</p>{reading && <p>价格时间：{reading.priced_as_of || '未知'} · 缺少新价格：{reading.stale_prices.join('、') || '无'}</p>}<label>调整上限 <input className="border" value={threshold} onChange={e => setThreshold(e.target.value)} /></label><button onClick={() => act(() => risk.update(item.id, threshold, item.version))}>保存</button><button onClick={() => act(() => risk.removeLimit(item.id, item.version))}>删除</button><h3>提醒历史</h3>{item.episodes.map(episode => <div key={episode.id}><p>提醒 {episode.reminder_item_id} · 开始 {episode.opened_at} · {episode.recovered_at ? `恢复 ${episode.recovered_at}` : '仍在越界'} · 数值 {percent(episode.last_value)}</p><p>涉及持仓：{episode.evidence?.positions.map(p => `${p.symbol} ${percent(p.weight)}`).join('、') || '未记录'}</p><Link href="/inbox">查看待办</Link></div>)}</div> })}{error && <p role="alert">{error}</p>}
  </section>
}
