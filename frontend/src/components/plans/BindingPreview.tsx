'use client'

import { useState } from 'react'
import Link from 'next/link'
import { bindingApi, type BindingPreviewResult } from '@/lib/binding-api'
import { newKey } from '@/lib/plans-api'

const names: Record<string, string> = {
  impact_coeff: '冲击系数', turnover_deadband: '换手死区', min_trade_notional: '最小交易金额',
  cash_buffer_pct: '现金缓冲', fit_target_to_capital: '资金适配',
}
const metricNames: Record<string, string> = { capital: '初始资金', costs: '交易成本', holdings_count: '持仓数量', turnover: '年化换手率', net_return: '净收益', deepest_fall: '最大回撤' }
const statusNames: Record<string, string> = { completed: '已完成', unavailable: '不可用' }
const show = (value: unknown) => value == null ? '暂无' : typeof value === 'string' ? value : JSON.stringify(value)

export function BindingPreview({ planId, version }: { planId: string; version: number }) {
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const [market, setMarket] = useState('us')
  const [cash, setCash] = useState('1000000')
  const [preview, setPreview] = useState<BindingPreviewResult | null>(null)
  const [account, setAccount] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [unknownDayAccepted, setUnknownDayAccepted] = useState(false)
  const [previewKey, setPreviewKey] = useState(newKey)
  const [bindingKey, setBindingKey] = useState(newKey)
  async function run(action: () => Promise<void>) {
    setBusy(true); setError('')
    try { await action() } catch (err) { setError(err instanceof Error ? err.message : '操作失败') } finally { setBusy(false) }
  }
  function reset() { setOpen(false); setPreview(null); setAccount(''); setError(''); setUnknownDayAccepted(false); setPreviewKey(newKey()); setBindingKey(newKey()) }
  if (!open) return <button type="button" onClick={() => setOpen(true)}>用于模拟跟踪</button>
  return <section aria-label="模拟跟踪预览">
    <h2>用于模拟跟踪 · V{version}</h2>
    {!preview && !account && <form onSubmit={(event) => { event.preventDefault(); void run(async () => setPreview(await bindingApi.preview(planId, version, { name: name.trim(), market, initial_cash: Number(cash) }, previewKey))) }}>
      <label>账户名称 <input required value={name} onChange={(event) => setName(event.target.value)} /></label>
      <label>市场 <select value={market} onChange={(event) => setMarket(event.target.value)}><option value="us">美股</option><option value="cn">A 股</option></select></label>
      <label>初始资金 <input required type="number" min="0.01" step="any" value={cash} onChange={(event) => setCash(event.target.value)} /></label>
      <button disabled={busy || !name.trim()} type="submit">生成预览</button>
    </form>}
    {preview && !account && <>
      <h3>配置差异</h3><table><thead><tr><th>字段</th><th>方案</th><th>账户</th><th>来源</th><th>执行影响</th></tr></thead><tbody>{preview.differences.map((row) => <tr key={row.field}><td>{names[row.field] ?? row.field}</td><td>{show(row.plan_value)}</td><td>{show(row.account_value)}</td><td>{row.source}</td><td>{row.effect}</td></tr>)}</tbody></table>
      <h3>复算变化</h3><p>同输入复算：{statusNames[preview.recompute.same_input.status] ?? preview.recompute.same_input.status} · {show(preview.recompute.same_input.experiment_id)}</p><p>账户条件复算：{statusNames[preview.recompute.account_conditions.status] ?? preview.recompute.account_conditions.status} · {show(preview.recompute.account_conditions.experiment_id)}</p>
      <table><thead><tr><th>指标</th><th>之前</th><th>之后</th></tr></thead><tbody>{preview.recompute.account_conditions.changes.map((row) => <tr key={row.metric}><td>{metricNames[row.metric] ?? row.metric}</td><td>{show(row.before)}</td><td>{show(row.after)}</td></tr>)}</tbody></table>
      <p>账户风控检查不包含在历史复算内，实际运行可能产生额外拒单。</p>
      <h3>待解决的问题</h3>{preview.recompute.blocking.length ? <ul>{preview.recompute.blocking.map((item, index) => <li key={`${item.code}-${index}`}>{item.detail}</li>)}</ul> : <p>没有列出的阻断项。</p>}
      <p>首次生效交易日：{show(preview.first_effective_trading_day)} {preview.effective_day_note}</p><p>异常处理：{show(preview.exception_policy)}</p><p>预览不会下单或成交。</p>
      {preview.first_effective_trading_day == null && <label><input type="checkbox" checked={unknownDayAccepted} onChange={(event) => setUnknownDayAccepted(event.target.checked)} />首次生效日未知，选择由下一次例行调仓决定</label>}
      <button type="button" disabled={busy || preview.recompute.blocking.length > 0 || !preview.recompute.account_conditions.experiment_id || (preview.first_effective_trading_day == null && !unknownDayAccepted)} onClick={() => void run(async () => setAccount((await bindingApi.bind(preview, bindingKey, unknownDayAccepted)).account.account_id))}>确认 V{preview.plan.version} 与复算 {show(preview.recompute.account_conditions.experiment_id)}</button>
    </>}
    {account && <p>已创建模拟账户。<Link href={`/paper?account_id=${encodeURIComponent(account)}`}>查看账户</Link></p>}
    <button type="button" onClick={reset}>{account ? '关闭' : '取消'}</button>
    {error && <p role="alert">{error}</p>}
  </section>
}
