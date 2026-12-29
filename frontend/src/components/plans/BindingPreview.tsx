'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { Eye } from 'lucide-react'
import { bindingApi, type BindingPreviewResult } from '@/lib/binding-api'
import { newKey } from '@/lib/plans-api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Notice } from '@/components/ui/notice'
import { Table, TBody, TD, TH, THead, TR } from '@/components/ui/table'

const names: Record<string, string> = {
  impact_coeff: '冲击系数', turnover_deadband: '换手死区', min_trade_notional: '最小交易金额',
  cash_buffer_pct: '现金缓冲', fit_target_to_capital: '资金适配',
}
const metricNames: Record<string, string> = { capital: '初始资金', costs: '交易成本', holdings_count: '持仓数量', turnover: '年化换手率', net_return: '净收益', deepest_fall: '最大回撤' }
const statusNames: Record<string, string> = { completed: '已完成', unavailable: '不可用' }
const show = (value: unknown) => value == null ? '暂无' : typeof value === 'string' ? value : JSON.stringify(value)

function metric(key: string, value: unknown, market: string) {
  if (key === 'costs' && value && typeof value === 'object' && 'total_friction' in value) value = value.total_friction
  if (value == null || value === '' || !Number.isFinite(Number(value))) return '未知'
  const number = Number(value)
  if (['deepest_fall', 'turnover', 'net_return'].includes(key)) {
    return ((key === 'deepest_fall' ? Math.abs(number) : number) * 100).toFixed(4) + '%'
  }
  return key === 'holdings_count' ? String(number) : number.toFixed(2) + (market === 'cn' ? ' 元' : ' 美元')
}

export function BindingPreview({ planId, version, defaultMarket, defaultCash }: {
  planId: string; version: number; defaultMarket?: string | null; defaultCash?: string
}) {
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const [market, setMarket] = useState(defaultMarket ?? 'us')
  const [cash, setCash] = useState(defaultCash ?? '1000000')
  const [preview, setPreview] = useState<BindingPreviewResult | null>(null)
  const [account, setAccount] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [unknownDayAccepted, setUnknownDayAccepted] = useState(false)
  const [previewKey, setPreviewKey] = useState(newKey)
  const [bindingKey, setBindingKey] = useState(newKey)
  const [expired, setExpired] = useState(false)
  useEffect(() => {
    if (!preview) return
    const remaining = Date.parse(preview.expires_at) - Date.now()
    const timer = window.setTimeout(() => setExpired(true), Math.min(Math.max(remaining, 0), 2147483647))
    return () => window.clearTimeout(timer)
  }, [preview])
  function refresh() {
    setPreview(null); setExpired(false); setUnknownDayAccepted(false); setPreviewKey(newKey()); setBindingKey(newKey())
    setError('')
  }
  async function run(action: () => Promise<void>) {
    setBusy(true); setError('')
    try { await action() } catch (err) { setError(err instanceof Error ? err.message : '操作失败') } finally { setBusy(false) }
  }
  function reset() { setOpen(false); setAccount(''); refresh() }
  if (!open) return <Button type="button" variant="outline" size="sm" onClick={() => setOpen(true)}><Eye className="mr-1.5 h-3.5 w-3.5" />用于模拟跟踪</Button>
  return <section aria-label="模拟跟踪预览" className="w-full space-y-4 rounded-xl border border-slate-200 bg-white p-5 text-left shadow-sm">
    <div className="space-y-1">
      <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900"><Eye className="h-4 w-4 text-blue-600" />用于模拟跟踪 · V{version}</h2>
      <p className="text-sm text-muted-foreground">先比对配置并复算，确认后才会创建模拟账户。</p>
    </div>
    {!preview && !account && <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); void run(async () => setPreview(await bindingApi.preview(planId, version, { name: name.trim(), market, initial_cash: Number(cash) }, previewKey))) }}>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="space-y-1.5">
          <Label htmlFor="binding-name">账户名称</Label>
          <Input id="binding-name" required className="h-9" value={name} onChange={(event) => setName(event.target.value)} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="binding-market">市场</Label>
          <NativeSelect id="binding-market" className="h-9" value={market} onChange={(event) => setMarket(event.target.value)}>
            <option value="us">美股</option>
            <option value="cn">A 股</option>
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="binding-cash">初始资金</Label>
          <Input id="binding-cash" required type="number" min="0.01" step="any" className="h-9" value={cash} onChange={(event) => setCash(event.target.value)} />
        </div>
      </div>
      <Button disabled={busy || !name.trim()} type="submit" size="sm">生成预览</Button>
    </form>}
    {preview && !account && <div className="space-y-4">
      <div className="space-y-2">
        <h3 className="text-sm font-semibold text-slate-900">配置差异</h3>
        <Table minWidth="min-w-[640px]">
          <THead><TR><TH>字段</TH><TH>方案</TH><TH>账户</TH><TH>来源</TH><TH>执行影响</TH></TR></THead>
          <TBody>
            {preview.differences.map((row) => <TR key={row.field}><TD>{names[row.field] ?? row.field}</TD><TD>{show(row.plan_value)}</TD><TD>{show(row.account_value)}</TD><TD>{row.source}</TD><TD>{row.effect}</TD></TR>)}
          </TBody>
        </Table>
      </div>
      <div className="space-y-2">
        <h3 className="text-sm font-semibold text-slate-900">复算变化</h3>
        <div className="space-y-1 rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-700">
          <p>同输入复算：{statusNames[preview.recompute.same_input.status] ?? preview.recompute.same_input.status} · {show(preview.recompute.same_input.experiment_id)}</p>
          <p>账户条件复算：{statusNames[preview.recompute.account_conditions.status] ?? preview.recompute.account_conditions.status} · {show(preview.recompute.account_conditions.experiment_id)}</p>
        </div>
        <Table minWidth="min-w-[420px]">
          <THead><TR><TH>指标</TH><TH>之前</TH><TH>之后</TH></TR></THead>
          <TBody>
            {preview.recompute.account_conditions.changes.map((row) => <TR key={row.metric}><TD>{metricNames[row.metric] ?? row.metric}</TD><TD>{metric(row.metric, row.before, market)}</TD><TD>{metric(row.metric, row.after, market)}</TD></TR>)}
          </TBody>
        </Table>
        <p className="text-xs text-muted-foreground">账户风控检查不包含在历史复算内，实际运行可能产生额外拒单。</p>
      </div>
      <div className="space-y-2">
        <h3 className="text-sm font-semibold text-slate-900">待解决的问题</h3>
        {preview.recompute.blocking.length ? <ul className="list-disc space-y-1 rounded-lg border border-amber-200 bg-amber-50/70 py-2 pl-8 pr-3 text-sm text-amber-900">{preview.recompute.blocking.map((item, index) => <li key={`${item.code}-${index}`}>{item.detail}</li>)}</ul> : <p className="text-sm text-slate-700">没有列出的阻断项。</p>}
      </div>
      <div className="space-y-1 rounded-lg border border-slate-200 bg-slate-50/60 px-3 py-2 text-sm text-slate-700">
        <p>首次生效交易日：{show(preview.first_effective_trading_day)} {preview.effective_day_note}</p>
        <p>预览有效至 {new Date(preview.expires_at).toLocaleString('zh-CN')}，有效期 30 分钟。</p>
        {preview.parity_coverage && <details>
          <summary>一致性仅在合成样例上验证（{preview.parity_coverage.markets.map((m) => m === 'cn' ? 'A 股' : '美股').join('、')}），真实市场执行尚未验证。</summary>
          <p>{preview.parity_coverage.limits}</p>
        </details>}
        <p className="text-xs text-muted-foreground">预览不会下单或成交。</p>
      </div>
      {preview.first_effective_trading_day == null && <label className="flex items-center gap-2 text-sm text-slate-700">
        <input type="checkbox" className="h-4 w-4 rounded border-slate-300" checked={unknownDayAccepted} onChange={(event) => setUnknownDayAccepted(event.target.checked)} />首次生效日未知，选择由下一次例行调仓决定
      </label>}
      {expired && <p role="alert">预览已过期，请重新复算。</p>}
      <Button type="button" variant="outline" disabled={busy} onClick={refresh}>修改账户条件并重新复算</Button>
      <Button type="button" disabled={busy || expired || preview.recompute.blocking.length > 0 || !preview.recompute.account_conditions.experiment_id || (preview.first_effective_trading_day == null && !unknownDayAccepted)} onClick={() => void run(async () => setAccount((await bindingApi.bind(preview, bindingKey, unknownDayAccepted)).account.account_id))}>确认 V{preview.plan.version} 与复算 {show(preview.recompute.account_conditions.experiment_id)}</Button>
    </div>}
    {account && <Notice tone="success">已创建模拟账户。<Link href={`/paper?account_id=${encodeURIComponent(account)}`} className="font-medium underline">查看账户</Link></Notice>}
    <div>
      <Button type="button" variant="outline" size="sm" disabled={busy} onClick={reset}>{account ? '关闭' : '取消'}</Button>
    </div>
    {error && <Notice tone="error" role="alert">{error}</Notice>}
  </section>
}
