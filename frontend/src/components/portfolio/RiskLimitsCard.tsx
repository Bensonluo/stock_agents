'use client'

import { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import { BellRing, Layers } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Notice } from '@/components/ui/notice'
import { kindNames, risk, type Reading, type RiskLimit, type SharedRisk } from '@/lib/risk-api'
import { percent } from '@/lib/portfolio-zh'

const metricNames: Record<string, string> = { max_single_weight: '最大单股权重', sector_weight: '行业权重', unclassified_share: '未分类占比' }
export function RiskLimitsCard({ portfolioId }: { portfolioId: string }) {
  const [shared, setShared] = useState<SharedRisk[]>([]), [limits, setLimits] = useState<RiskLimit[]>([]), [readings, setReadings] = useState<Reading[]>([])
  const [metric, setMetric] = useState('max_single_weight'), [scope, setScope] = useState(''), [threshold, setThreshold] = useState('0.2'), [error, setError] = useState('')
  const load = useCallback(async () => { const [a, b] = await Promise.all([risk.shared(portfolioId), risk.limits(portfolioId)]); setShared(a.items); setLimits(b.items) }, [portfolioId])
  useEffect(() => { setReadings([]); load().catch(() => setError('无法读取组合风险')) }, [load])
  async function act(fn: () => Promise<unknown>) { try { await fn(); await load(); setError('') } catch { setError('操作失败，请检查输入或刷新后重试') } }
  return <div className="space-y-4">
    <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="space-y-1 p-5 pb-3">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900"><Layers className="h-4 w-4 text-blue-600" aria-hidden />共同风险</h2>
        <CardDescription>按已确认的共同风险标签汇总组合内各持仓的权重。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 p-5 pt-0">
        {shared.length === 0 && <p className="text-sm text-muted-foreground">暂无已确认的共同风险</p>}
        {shared.map(item => <div key={`${item.kind}:${item.tag}`} className="rounded-lg border border-slate-200 bg-slate-50/50 p-3 text-sm">
          <p className="font-medium text-slate-900">{item.label} · {kindNames[item.kind]} · {percent(item.total_weight)}</p>
          <details className="mt-2">
            <summary className="cursor-pointer text-xs font-medium text-blue-700 hover:underline">点开查看原话</summary>
            <div className="mt-2 space-y-2 border-t border-slate-200 pt-2">
              {item.positions.map(position => <div key={position.symbol} className="space-y-1">
                <p className="font-medium text-slate-700">{position.symbol} · {percent(position.weight)}</p>
                {position.theses.map(thesis => <p key={thesis.id} className="text-xs"><Link className="text-blue-700 underline-offset-4 hover:underline" href={`/watchlist/${encodeURIComponent(thesis.watch_item_id)}`}>{thesis.statement}</Link></p>)}
              </div>)}
            </div>
          </details>
        </div>)}
      </CardContent>
    </Card>

    <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="space-y-1 p-5 pb-3">
        <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900"><BellRing className="h-4 w-4 text-blue-600" aria-hidden />风险上限与提醒</h2>
        <CardDescription>行情未接入时无法确认恢复；权重来自观察组合。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 p-5 pt-0">
        <form className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_140px_auto_auto] sm:items-end" onSubmit={event => event.preventDefault()}>
          <div className="space-y-1.5">
            <Label htmlFor="limit-metric">指标</Label>
            <NativeSelect id="limit-metric" value={metric} onChange={e => setMetric(e.target.value)}>{Object.entries(metricNames).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</NativeSelect>
          </div>
          {metric === 'sector_weight' && <div className="space-y-1.5"><Label htmlFor="limit-scope">行业</Label><Input id="limit-scope" value={scope} onChange={e => setScope(e.target.value)} /></div>}
          <div className="space-y-1.5"><Label htmlFor="limit-threshold">上限（小数）</Label><Input id="limit-threshold" inputMode="decimal" value={threshold} onChange={e => setThreshold(e.target.value)} /></div>
          <Button type="button" onClick={() => act(() => risk.create({portfolio_id: portfolioId, metric, scope: metric === 'sector_weight' ? scope : null, threshold, expected_version: 0}))}>添加上限</Button>
          <Button type="button" variant="outline" onClick={() => act(async () => setReadings((await risk.evaluate(portfolioId)).items))}>检查上限</Button>
        </form>

        {limits.map(item => { const reading = readings.find(r => r.limit_id === item.id); return <div key={item.id} className="space-y-3 rounded-lg border border-slate-200 bg-white p-4">
          <p className="text-sm font-medium text-slate-900">{metricNames[item.metric]} {item.scope} · 上限 {percent(item.threshold)} · 当前 {reading ? percent(reading.value) : '未检查'} {reading?.breached ? '· 越界' : ''}</p>
          {reading && <p className="text-xs text-muted-foreground">价格时间：{reading.priced_as_of || '未知'} · 缺少新价格：{reading.stale_prices.join('、') || '无'}</p>}
          <div className="flex flex-wrap items-end gap-2">
            <div className="space-y-1"><Label htmlFor={`limit-adjust-${item.id}`} className="text-xs text-muted-foreground">调整上限</Label><Input id={`limit-adjust-${item.id}`} inputMode="decimal" className="h-9 w-32" value={threshold} onChange={e => setThreshold(e.target.value)} /></div>
            <Button type="button" size="sm" onClick={() => act(() => risk.update(item.id, threshold, item.version))}>保存</Button>
            <Button type="button" size="sm" variant="outline" onClick={() => act(() => risk.removeLimit(item.id, item.version))}>删除</Button>
          </div>
          <div className="space-y-2 border-t border-slate-100 pt-3">
            <h3 className="text-xs font-semibold text-slate-500">提醒历史</h3>
            {item.episodes.length === 0
              ? <p className="text-xs text-muted-foreground">暂无提醒</p>
              : item.episodes.map(episode => <div key={episode.id} className="space-y-1 rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-600">
                <p className="text-slate-700">提醒 {episode.reminder_item_id} · 开始 {episode.opened_at} · {episode.recovered_at ? `恢复 ${episode.recovered_at}` : '仍在越界'} · 数值 {percent(episode.last_value)}</p>
                <p>涉及持仓：{episode.evidence?.positions.map(p => `${p.symbol} ${percent(p.weight)}`).join('、') || '未记录'}</p>
                <Link className="inline-block font-medium text-blue-700 underline-offset-4 hover:underline" href="/inbox">查看待办</Link>
              </div>)}
          </div>
        </div> })}
        {error && <Notice tone="error" role="alert">{error}</Notice>}
      </CardContent>
    </Card>
  </div>
}
