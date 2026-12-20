'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { newKey, plansApi, type Plan, type PlanVersion } from '@/lib/plans-api'
import { BindingPreview } from './BindingPreview'

const labels: Record<string, string> = {
  universe: '股票池', symbols: '股票代码', strategies: '策略', allocation_method: '资金分配',
  rebalance_freq: '调仓频率', impact_coeff: '冲击系数', benchmark: '基准',
  turnover_deadband: '换手死区', min_trade_notional: '最小交易金额', cash_buffer_pct: '现金缓冲',
  fit_target_to_capital: '资金适配', period: '历史窗口', initial_cash: '初始资金',
}
const display = (value: unknown) => value == null ? '未提供' : typeof value === 'string' ? value : JSON.stringify(value, null, 2)
const readable = 'whitespace-pre-wrap break-words overflow-x-auto max-w-full'

export function PlanDetail({ id }: { id: string }) {
  const [plan, setPlan] = useState<Plan | null>(null)
  const [selected, setSelected] = useState(0)
  const [other, setOther] = useState(1)
  const [params, setParams] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [differences, setDifferences] = useState<Record<string, {before: unknown; after: unknown}> | null>(null)
  const [key, setKey] = useState(newKey)
  const [copyName, setCopyName] = useState('')
  const [copyId, setCopyId] = useState('')
  useEffect(() => { plansApi.get(id).then((value) => { setPlan(value); setSelected(value.current_version); setParams(JSON.stringify(value.versions.at(-1)?.params, null, 2)) }).catch((err: Error) => setError(err.message)) }, [id])
  async function action(run: () => Promise<void>) { setBusy(true); setError(''); try { await run() } catch (err) { setError(err instanceof Error ? err.message : '操作失败') } finally { setBusy(false) } }
  if (!plan) return <p role={error ? 'alert' : undefined}>{error || '加载中'}</p>
  const version: PlanVersion | undefined = plan.versions.find((item) => item.version === selected)
  return <div className="space-y-4">
    <h1>{plan.name}</h1>
    <label>查看版本 <select value={selected} onChange={(event) => { const number = Number(event.target.value); setSelected(number); setParams(JSON.stringify(plan.versions.find((item) => item.version === number)?.params, null, 2)) }}>{plan.versions.map((item) => <option key={item.id} value={item.version}>V{item.version}</option>)}</select></label>
    {version && <section>
      <h2>V{version.version} · {version.experiment_id ? '已有本版实验' : '草稿，尚未回测'}</h2>
      <BindingPreview key={version.id} planId={id} version={version.version} />
      <p>来源类型：{version.source?.kind ?? '未知'} · 市场：{version.source?.market ?? '未知'}</p>
      {version.source?.kind === 'walk_forward' && <p>此固定方案使用组合回测的分配和风险规则，可能不同于前推候选；拼接曲线不是本方案业绩。</p>}
      <p>{(version.experiment ?? version.source)?.view_only ? '仅能查看结果，输入未归档。' : '输入归档情况见实验。'}</p>
      <h3>参数</h3><dl>{Object.entries(version.params).map(([field, value]) => <div key={field}><dt>{labels[field] ?? field}</dt><dd>{display(value)}</dd></div>)}</dl>
      <h3>成分与日期</h3><p className={readable}>{display((version.experiment ?? version.source)?.constituents)} · 截至 {(version.experiment ?? version.source)?.constituents_as_of ?? '未知'}</p><pre className={readable}>{display((version.experiment ?? version.source)?.membership)}</pre>
      <h3>限制</h3><pre className={readable}>{display((version.experiment ?? version.source)?.limitations)}</pre>
      <h3>本版业绩</h3><pre className={readable}>{version.performance == null ? '本版尚无回测结果' : display(version.performance)}</pre>
      {version.factor_mapping && <p>{version.factor_mapping.reason === 'factor_not_registered' ? '因子未注册，不能运行此规则。' : `按单因子横截面选股运行 · ${version.factor_mapping.name_zh ?? version.factor_mapping.factor} · 方向 ${version.factor_mapping.direction === 'assumed_higher' ? '假定数值越高越优' : '数值越高越优'}`}</p>}
      {!version.factor_mapping?.reason && version.experiment_id === null && version.version === plan.current_version && <button disabled={busy} type="button" onClick={() => action(async () => { await plansApi.run(version, key); setPlan(await plansApi.get(id)); setKey(newKey()) })}>运行本版草稿</button>}
    </section>}
    <section><h2>编辑并生成新草稿</h2><p>编辑参数不会改变已有版本或模拟账户。</p><label>调仓频率 <select value={(() => { try { return JSON.parse(params).rebalance_freq ?? '' } catch { return '' } })()} onChange={(event) => { try { const value = JSON.parse(params); setParams(JSON.stringify({ ...value, rebalance_freq: event.target.value }, null, 2)) } catch { setError('请先修正参数') } }}><option value="">未设置</option><option value="daily">每日</option><option value="weekly">每周</option><option value="biweekly">每两周</option><option value="monthly">每月</option></select></label><label>完整参数（JSON）<textarea value={params} onChange={(event) => setParams(event.target.value)} rows={12} /></label><button disabled={busy} type="button" onClick={() => action(async () => { const value: unknown = JSON.parse(params); if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('参数须为对象'); const next = await plansApi.version(id, plan.current_version, value as Record<string, unknown>, key); setPlan(next); setSelected(next.current_version); setKey(newKey()) })}>保存为新版本</button></section>
    <section><h2>版本对照</h2><label>对照版本 <select value={other} onChange={(event) => setOther(Number(event.target.value))}>{plan.versions.map((item) => <option key={item.id} value={item.version}>V{item.version}</option>)}</select></label><button type="button" onClick={() => action(async () => setDifferences((await plansApi.compare(id, other, selected)).differences))}>比较版本</button>{differences && <table><thead><tr><th>字段</th><th>V{other}</th><th>V{selected}</th></tr></thead><tbody>{Object.entries(differences).map(([field, values]) => <tr key={field}><td>{labels[field] ?? field}</td><td>{display(values.before)}</td><td>{display(values.after)}</td></tr>)}</tbody></table>}</section>
    <section><h2>复制方案</h2><label>新方案名称 <input value={copyName} onChange={(event) => setCopyName(event.target.value)} /></label><button type="button" disabled={busy || !copyName.trim()} onClick={() => action(async () => { const copy = await plansApi.copy(id, plan.current_version, copyName.trim(), key); setCopyId(copy.id); setKey(newKey()) })}>复制当前版本</button>{copyId && <Link href={`/plans/${copyId}`}>查看复制的方案</Link>}</section>
    {error && <p role="alert">{error}</p>}
  </div>
}
