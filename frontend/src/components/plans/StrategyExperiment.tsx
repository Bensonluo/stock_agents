'use client'

import { useEffect, useState } from 'react'
import { experimentApi, type Candidate, type ExperimentPlan, type ExperimentRun } from '@/lib/strategy-experiment-api'

export function StrategyExperiment() {
  const [idea, setIdea] = useState('')
  const [archive, setArchive] = useState('')
  const [strategy, setStrategy] = useState('cross_sectional')
  const [buffers, setBuffers] = useState('0,0.5')
  const [frequency, setFrequency] = useState('monthly')
  const [impact, setImpact] = useState('0.5')
  const [parallel, setParallel] = useState('1')
  const [seconds, setSeconds] = useState('120')
  const [qualitativeConfirmed, setQualitativeConfirmed] = useState(false)
  const [plan, setPlan] = useState<ExperimentPlan | null>(null)
  const [confirmed, setConfirmed] = useState(false)
  const [run, setRun] = useState<ExperimentRun | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    if (!run || !['queued', 'running'].includes(run.status)) return
    const timer = window.setTimeout(() => { experimentApi.get(run.id).then(setRun).catch((err: Error) => setError(err.message)) }, 1000)
    return () => window.clearTimeout(timer)
  }, [run])
  async function propose() {
    setError(''); setPlan(null); setConfirmed(false); setQualitativeConfirmed(false)
    const values = buffers.split(',').map((s) => s.trim())
    if (values.length > 8) { setError(`请求了 ${values.length} 组，最多 8 组。`); return }
    if (values.some((value) => value === '' || !Number.isFinite(Number(value)))) { setError('请输入有效参数。'); return }
    try { setPlan(await experimentApi.plan(idea, archive, { strategy, param_sets: values.map((value) => ({ selection_buffer: Number(value) })), rebalance_freq: frequency, impact_coeff: Number(impact), parallel: Number(parallel), seconds: Number(seconds) })) } catch (err) { setError((err as Error).message) }
  }
  async function start() {
    if (!plan || !confirmed || !qualitativeConfirmed) return
    try { setRun(await experimentApi.start(archive, plan)) } catch (err) { setError((err as Error).message) }
  }
  async function cancel() {
    if (!run) return
    try { setRun(await experimentApi.cancel(run)) } catch (err) { setError((err as Error).message) }
  }
  const candidates = run?.result?.candidates ?? Object.entries(run?.evidence ?? {}).filter(([key]) => key.startsWith('candidate:')).map(([, value]) => value as Candidate)
  return <section aria-label="策略实验"><h2>隔离策略实验</h2><p>只使用已有实验归档的输入，不连接实时行情；定性条件不参与回测。</p>
    <label>想法<textarea value={idea} onChange={(e) => setIdea(e.target.value)} /></label>
    <label>已有实验编号<input value={archive} onChange={(e) => setArchive(e.target.value)} /></label>
    <label>策略键<input value={strategy} onChange={(e) => setStrategy(e.target.value)} /></label>
    <label>选股缓冲参数（逗号分隔）<input value={buffers} onChange={(e) => setBuffers(e.target.value)} /></label>
    <label>调仓频率<select value={frequency} onChange={(e) => setFrequency(e.target.value)}><option value="daily">每日</option><option value="weekly">每周</option><option value="biweekly">每两周</option><option value="monthly">每月</option></select></label>
    <label>冲击成本系数<input type="number" min="0" max="5" step="0.01" value={impact} onChange={(e) => setImpact(e.target.value)} /></label>
    <label>并行预算<input type="number" min="1" max="2" value={parallel} onChange={(e) => setParallel(e.target.value)} /></label>
    <label>时间预算（秒）<input type="number" min="1" max="120" value={seconds} onChange={(e) => setSeconds(e.target.value)} /></label>
    <button type="button" onClick={propose}>查看映射和计划</button>
    {error && <p role="alert">{error}</p>}
    {plan && <div><h3>映射和白名单</h3><p>策略：{plan.strategy}；股票池：{plan.universe.join('、')}</p><pre>{JSON.stringify(plan.whitelist, null, 2)}</pre>
      <h3>定性条件（不参与计算）</h3><ul>{plan.qualitative.map((item) => <li key={item}>{item}</li>)}</ul>
      <p>目标：按样本内总收益比较参数组</p><p>对照：{JSON.stringify(plan.control)}</p><p>可见数据：{JSON.stringify(plan.visible_data)}</p><p>成本假设：{JSON.stringify(plan.cost_assumptions)}</p><p>指标：{plan.metrics.join('、')}</p><p>保留测试段：{JSON.stringify(plan.held_out_segment)}；测试段从现金开始，不使用测试段之前的数据预热。</p><p>参数组：{JSON.stringify(plan.param_sets)}</p><p>预算：{plan.budget.param_sets} 组，并行 {plan.budget.parallel}，{plan.budget.seconds} 秒；当前按顺序执行。</p>
      <label><input type="checkbox" checked={qualitativeConfirmed} onChange={(e) => setQualitativeConfirmed(e.target.checked)} />确认定性条件不参与计算</label>
      <label><input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />确认实验计划</label><button type="button" disabled={!confirmed || !qualitativeConfirmed || !!run} onClick={start}>确认并运行</button></div>}
    {run && <div><h3>实验进度</h3><p>状态：{run.status}；已尝试 {run.used.param_sets ?? 0} 组；已完成 {candidates.length} 组；失败 {candidates.filter((item) => item.status === 'failed').length} 组；无效 {candidates.filter((item) => item.status === 'invalid').length} 组；并行达到 {run.used.parallel_reached ?? 0}；停止原因：{run.stop_reason ?? '无'}</p>
      {['queued', 'running'].includes(run.status) && <button type="button" onClick={cancel}>取消实验</button>}
      <table><caption>参数组结果</caption><thead><tr><th>组</th><th>参数</th><th>状态</th><th>样本内</th><th>原因</th></tr></thead><tbody>{candidates.map((item) => <tr key={item.index}><td>{item.index + 1}</td><td>{JSON.stringify(item.params)}</td><td>{item.status}</td><td>{JSON.stringify(item.in_sample ?? null)}</td><td>{item.reason ?? '—'}</td></tr>)}</tbody></table>
      <p>选中组：{run.result?.chosen == null ? '暂无' : run.result.chosen + 1}；保留段：{JSON.stringify(run.result?.held_out ?? null)}</p><p>未完成：{(run.result?.missing ?? []).join('、') || '无'}</p></div>}
  </section>
}
