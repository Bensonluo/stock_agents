'use client'

import { useEffect, useState } from 'react'
import { FlaskConical, ListChecks, Play } from 'lucide-react'
import { experimentApi, type Candidate, type ExperimentPlan, type ExperimentRun } from '@/lib/strategy-experiment-api'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Notice } from '@/components/ui/notice'
import { Table, TBody, TD, TH, THead, TR } from '@/components/ui/table'
import { Textarea } from '@/components/ui/textarea'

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
  return <section aria-label="策略实验" className="space-y-5">
    <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="p-5 pb-4">
        <CardTitle className="flex items-center gap-2 text-base"><FlaskConical className="h-4 w-4 text-blue-600" />隔离策略实验</CardTitle>
        <CardDescription>只使用已有实验归档的输入，不连接实时行情；定性条件不参与回测。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 p-5 pt-0">
        <div className="space-y-1.5">
          <Label htmlFor="exp-idea">想法</Label>
          <Textarea id="exp-idea" rows={3} value={idea} onChange={(e) => setIdea(e.target.value)} />
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="space-y-1.5">
            <Label htmlFor="exp-archive">已有实验编号</Label>
            <Input id="exp-archive" className="h-9" value={archive} onChange={(e) => setArchive(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="exp-strategy">策略键</Label>
            <Input id="exp-strategy" className="h-9" value={strategy} onChange={(e) => setStrategy(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="exp-buffers">选股缓冲参数（逗号分隔）</Label>
            <Input id="exp-buffers" className="h-9" value={buffers} onChange={(e) => setBuffers(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="exp-frequency">调仓频率</Label>
            <NativeSelect id="exp-frequency" className="h-9" value={frequency} onChange={(e) => setFrequency(e.target.value)}>
              <option value="daily">每日</option>
              <option value="weekly">每周</option>
              <option value="biweekly">每两周</option>
              <option value="monthly">每月</option>
            </NativeSelect>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="exp-impact">冲击成本系数</Label>
            <Input id="exp-impact" className="h-9" type="number" min="0" max="5" step="0.01" value={impact} onChange={(e) => setImpact(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="exp-parallel">并行预算</Label>
            <Input id="exp-parallel" className="h-9" type="number" min="1" max="2" value={parallel} onChange={(e) => setParallel(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="exp-seconds">时间预算（秒）</Label>
            <Input id="exp-seconds" className="h-9" type="number" min="1" max="120" value={seconds} onChange={(e) => setSeconds(e.target.value)} />
          </div>
        </div>
        <div className="flex justify-end">
          <Button type="button" onClick={propose}><ListChecks className="mr-1.5 h-4 w-4" />查看映射和计划</Button>
        </div>
        {error && <Notice tone="error" role="alert">{error}</Notice>}
      </CardContent>
    </Card>

    {plan && <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="p-5 pb-4">
        <CardTitle className="text-base">映射和白名单</CardTitle>
        <CardDescription>策略：{plan.strategy}；股票池：{plan.universe.join('、')}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 p-5 pt-0">
        <pre className="max-w-full overflow-x-auto rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">{JSON.stringify(plan.whitelist, null, 2)}</pre>
        <div className="space-y-1.5">
          <h3 className="text-sm font-semibold text-slate-900">定性条件（不参与计算）</h3>
          <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">{plan.qualitative.map((item) => <li key={item}>{item}</li>)}</ul>
        </div>
        <div className="grid gap-2 rounded-lg border border-slate-200 bg-slate-50/60 p-3 text-xs text-slate-600">
          <p className="text-sm text-slate-800">目标：按样本内总收益比较参数组</p>
          <p className="break-words">对照：{JSON.stringify(plan.control)}</p>
          <p className="break-words">可见数据：{JSON.stringify(plan.visible_data)}</p>
          <p className="break-words">成本假设：{JSON.stringify(plan.cost_assumptions)}</p>
          <p>指标：{plan.metrics.join('、')}</p>
          <p className="break-words">保留测试段：{JSON.stringify(plan.held_out_segment)}；测试段从现金开始，不使用测试段之前的数据预热。</p>
          <p className="break-words">参数组：{JSON.stringify(plan.param_sets)}</p>
          <p className="font-medium text-slate-800">预算：{plan.budget.param_sets} 组，并行 {plan.budget.parallel}，{plan.budget.seconds} 秒；当前按顺序执行。</p>
        </div>
        <div className="space-y-2 border-t border-slate-100 pt-3">
          <label className="flex items-center gap-2 text-sm text-slate-700"><input type="checkbox" checked={qualitativeConfirmed} onChange={(e) => setQualitativeConfirmed(e.target.checked)} className="h-4 w-4 rounded border-slate-300" />确认定性条件不参与计算</label>
          <label className="flex items-center gap-2 text-sm text-slate-700"><input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} className="h-4 w-4 rounded border-slate-300" />确认实验计划</label>
        </div>
        <div className="flex justify-end">
          <Button type="button" disabled={!confirmed || !qualitativeConfirmed || !!run} onClick={start}><Play className="mr-1.5 h-4 w-4" />确认并运行</Button>
        </div>
      </CardContent>
    </Card>}

    {run && <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 p-5 pb-4">
        <CardTitle className="text-base">实验进度</CardTitle>
        {['queued', 'running'].includes(run.status) && <Button type="button" size="sm" variant="outline" onClick={cancel}>取消实验</Button>}
      </CardHeader>
      <CardContent className="space-y-4 p-5 pt-0">
        <p className="rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-700 break-words">状态：{run.status}；已尝试 {run.used.param_sets ?? 0} 组；已完成 {candidates.length} 组；失败 {candidates.filter((item) => item.status === 'failed').length} 组；无效 {candidates.filter((item) => item.status === 'invalid').length} 组；并行达到 {run.used.parallel_reached ?? 0}；停止原因：{run.stop_reason ?? '无'}</p>
        <Table minWidth="min-w-[760px]">
          <caption className="pb-2 text-left text-xs text-muted-foreground">参数组结果</caption>
          <THead><TR><TH>组</TH><TH>参数</TH><TH>状态</TH><TH>样本内</TH><TH>原因</TH></TR></THead>
          <TBody>
            {candidates.map((item) => <TR key={item.index}><TD>{item.index + 1}</TD><TD className="break-all">{JSON.stringify(item.params)}</TD><TD>{item.status}</TD><TD className="break-all">{JSON.stringify(item.in_sample ?? null)}</TD><TD>{item.reason ?? '—'}</TD></TR>)}
          </TBody>
        </Table>
        <div className="space-y-1 text-sm text-slate-700 break-words">
          <p>选中组：{run.result?.chosen == null ? '暂无' : run.result.chosen + 1}；保留段：{JSON.stringify(run.result?.held_out ?? null)}</p>
          <p>未完成：{(run.result?.missing ?? []).join('、') || '无'}</p>
        </div>
      </CardContent>
    </Card>}
  </section>
}
