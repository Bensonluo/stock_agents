'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { Copy, FileDiff, GitBranch, PencilLine, Play, Save } from 'lucide-react'
import { newKey, plansApi, type Plan, type PlanVersion } from '@/lib/plans-api'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Notice } from '@/components/ui/notice'
import { PageSkeleton } from '@/components/ui/skeleton'
import { PlanComparison } from './PlanComparison'
import { Textarea } from '@/components/ui/textarea'
import { BindingPreview } from './BindingPreview'
import { marketZh } from '@/lib/key-vocabulary'
import { RecordRows } from './RecordRows'
import { pairsReading } from '@/lib/compact-reading'

const labels: Record<string, string> = {
  universe: '股票池', symbols: '股票代码', strategies: '策略', allocation_method: '资金分配',
  rebalance_freq: '调仓频率', impact_coeff: '冲击系数', benchmark: '基准',
  turnover_deadband: '换手死区', min_trade_notional: '最小交易金额', cash_buffer_pct: '现金缓冲',
  fit_target_to_capital: '资金适配', period: '历史窗口', initial_cash: '初始资金',
}

export function PlanDetail({ id }: { id: string }) {
  const [plan, setPlan] = useState<Plan | null>(null)
  const [selected, setSelected] = useState(0)
  const [other, setOther] = useState(1)
  const [params, setParams] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [key, setKey] = useState(newKey)
  const [copyName, setCopyName] = useState('')
  const [copyId, setCopyId] = useState('')
  function select(value: Plan, number: number) {
    setSelected(number)
    setParams(JSON.stringify(value.versions.find((item) => item.version === number)?.params, null, 2))
    setKey(newKey())
  }
  useEffect(() => {
    let live = true
    plansApi.get(id).then((value) => {
      if (!live) return
      const version = Number(new URLSearchParams(window.location.search).get('version'))
      setPlan(value)
      select(value, value.versions.some((v) => v.version === version) ? version : value.current_version)
    }).catch((err: Error) => { if (live) setError(err.message) })
    return () => { live = false }
  }, [id])
  async function action(run: () => Promise<void>) { setBusy(true); setError(''); try { await run() } catch (err) { setError(err instanceof Error ? err.message : '操作失败') } finally { setBusy(false) } }
  if (!plan) return error ? <Notice tone="error" role="alert">{error}</Notice> : <PageSkeleton cards={2} rows={3} />
  const version: PlanVersion | undefined = plan.versions.find((item) => item.version === selected)
  const draft: Record<string, unknown> = (() => {
    try { return JSON.parse(params) ?? {} } catch { return {} }
  })()
  function update(field: string, value: unknown) {
    try { setParams(JSON.stringify({ ...JSON.parse(params), [field]: value }, null, 2)) }
    catch { setError('请先修正完整参数。') }
  }
  const canPreview = version?.experiment_id && !version.factor_mapping && !(version.experiment ?? version.source)?.view_only
  return <div className="space-y-5">
    <header className="flex flex-wrap items-start justify-between gap-4">
      <div className="flex items-start gap-4">
        <div className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-600 to-indigo-600 shadow-lg shadow-blue-600/20">
          <GitBranch className="h-5 w-5 text-white" />
        </div>
        <div className="space-y-1.5">
          <p className="text-xs font-medium tracking-widest text-blue-700">研究方案</p>
          <h1 className="text-2xl font-bold tracking-tight md:text-3xl">{plan.name}</h1>
        </div>
      </div>
      <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 shadow-sm">
        <Label htmlFor="plan-version" className="text-xs text-muted-foreground">查看版本</Label>
        <NativeSelect id="plan-version" className="h-8 w-24 border-0 shadow-none" disabled={busy} value={selected} onChange={(event) => select(plan, Number(event.target.value))}>
          {plan.versions.map((item) => <option key={item.id} value={item.version}>V{item.version}</option>)}
        </NativeSelect>
      </div>
    </header>
    {version && <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 p-5 pb-3">
        <CardTitle className="text-base">V{version.version} · {version.experiment_id ? '已有本版实验' : '草稿，尚未回测'}</CardTitle>
        {canPreview && <BindingPreview key={version.id} planId={id} version={version.version}
          defaultMarket={version.experiment?.market ?? version.source?.market}
          defaultCash={String(version.params.initial_cash ?? '1000000')} />}
      </CardHeader>
      <CardContent className="space-y-4 p-5 pt-0">
        <p className="text-sm text-slate-600">来源类型：{version.source?.kind ?? '未知'} · 市场：{marketZh(version.source?.market) ?? '未知'}</p>
        {version.experiment_id && <p className="text-xs text-muted-foreground">本版实验编号：<span className="font-mono text-slate-700 break-all">{version.experiment_id}</span></p>}
        {version.source?.kind === 'walk_forward' && <Notice tone="warning">此固定方案使用组合回测的分配和风险规则，可能不同于前推候选；拼接曲线不是本方案业绩。</Notice>}
        {version.factor_mapping && <p className="text-sm">模拟账户暂不支持等价执行单因子规则。</p>}
        {version.experiment_id && !version.factor_mapping && (version.experiment ?? version.source)?.view_only && <div className="space-y-2">
          <p className="text-sm">快速试算未归档输入。按账户条件预览需重新获取数据，原版本和结果将保留。</p>
          <Button type="button" variant="outline" disabled={busy} onClick={() => {
            if (!window.confirm('重新获取行情，新建版本并保存输入后回测？新行情可能不同，原始输入无法补录。')) return
            void action(async () => {
              const next = await plansApi.version(id, plan.current_version, { ...version.params, export_inputs: true }, key)
              setPlan(next)
              select(next, next.current_version)
              const fresh = next.versions.at(-1)
              if (!fresh) throw new Error('未能读取新草稿')
              const runKey = newKey()
              setKey(runKey)
              await plansApi.run(fresh, runKey)
              setPlan(await plansApi.get(id))
              setKey(newKey())
            })
          }}>另存并重跑，准备模拟</Button>
        </div>}
        {version.experiment?.comparison_basis && <p className="break-all text-xs text-muted-foreground">
          {version.experiment.view_only ? '仅保留结果' : '已保存输入'} · {version.experiment.comparison_basis.start ?? '未知'} 至 {version.experiment.comparison_basis.end ?? '未知'} · 面板 {version.experiment.comparison_basis.panel ?? '未知'}
        </p>}
        <div className="space-y-2">
          <h3 className="text-sm font-semibold text-slate-900">参数</h3>
          <dl className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {Object.entries(version.params).map(([field, value]) => <div key={field} className="rounded-lg border border-slate-200 bg-slate-50/60 px-3 py-2">
              <dt className="text-xs text-muted-foreground">{labels[field] ?? field}</dt>
              <dd className="text-sm text-slate-800 break-words whitespace-pre-wrap">{typeof value === 'string' ? value : pairsReading(value)}</dd>
            </div>)}
          </dl>
        </div>
        <div className="space-y-2">
          <h3 className="text-sm font-semibold text-slate-900">成分与日期</h3>
          <p className="text-sm text-slate-700 break-words">{pairsReading((version.experiment ?? version.source)?.constituents)} · 截至 {(version.experiment ?? version.source)?.constituents_as_of ?? '未知'}</p>
          <RecordRows value={(version.experiment ?? version.source)?.membership} />
        </div>
        <div className="space-y-2">
          <h3 className="text-sm font-semibold text-slate-900">限制</h3>
          <RecordRows value={(version.experiment ?? version.source)?.limitations} />
        </div>
        <div className="space-y-2">
          <h3 className="text-sm font-semibold text-slate-900">本版业绩</h3>
          <RecordRows value={version.performance} empty="本版尚无回测结果" metrics />
        </div>
        {version.factor_mapping && <p className="rounded-lg border border-blue-100 bg-blue-50/60 px-3 py-2 text-sm text-blue-900 break-words">{version.factor_mapping.reason === 'factor_not_registered' ? '因子未注册，不能运行此规则。' : `按单因子横截面选股运行 · ${version.factor_mapping.name_zh ?? version.factor_mapping.factor} · 方向 ${version.factor_mapping.direction === 'assumed_higher' ? '假定数值越高越优' : '数值越高越优'}`}</p>}
        {!version.factor_mapping?.reason && version.experiment_id === null && version.version === plan.current_version && <div className="flex justify-end"><Button disabled={busy} type="button" onClick={() => action(async () => { await plansApi.run(version, key); setPlan(await plansApi.get(id)); setKey(newKey()) })}><Play className="mr-1.5 h-4 w-4" />运行本版草稿</Button></div>}
      </CardContent>
    </Card>}
    <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="p-5 pb-4">
        <CardTitle className="flex items-center gap-2 text-base"><PencilLine className="h-4 w-4 text-blue-600" />编辑并生成新草稿</CardTitle>
        <CardDescription>编辑参数不会改变已有版本或模拟账户。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 p-5 pt-0">
        <div className="space-y-1.5">
          <Label htmlFor="plan-edit-freq">调仓频率</Label>
          <NativeSelect id="plan-edit-freq" className="h-9 w-48" value={String(draft.rebalance_freq ?? '')} onChange={(event) => update('rebalance_freq', event.target.value || undefined)}>
            <option value="">未设置</option>
            <option value="daily">每日</option>
            <option value="weekly">每周</option>
            <option value="biweekly">每两周</option>
            <option value="monthly">每月</option>
          </NativeSelect>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {['initial_cash', 'impact_coeff', 'turnover_deadband', 'min_trade_notional', 'cash_buffer_pct', 'selection_buffer'].map((field) => (
            <div className="space-y-1.5" key={field}>
              <Label htmlFor={'edit-' + field}>{labels[field] ?? '选股缓冲'}</Label>
              <Input id={'edit-' + field} type="number" min="0" step="any" value={String(draft[field] ?? '')}
                onChange={(e) => update(field, e.target.value)} />
            </div>
          ))}
        </div>
        <div className="flex flex-wrap gap-4 text-sm">
          <label><input type="checkbox" checked={draft.fit_target_to_capital === true}
            onChange={(e) => update('fit_target_to_capital', e.target.checked)} /> 按资金适配目标</label>
          <label><input type="checkbox" checked={draft.export_inputs === true}
            onChange={(e) => update('export_inputs', e.target.checked)} /> 保存输入，供模拟复算</label>
        </div>
        <details className="space-y-1.5">
          <summary>高级参数</summary>
          <Label htmlFor="plan-edit-params">完整参数（JSON）</Label>
          <Textarea id="plan-edit-params" className="font-mono text-xs" value={params} onChange={(event) => setParams(event.target.value)} rows={12} />
        </details>
        <div className="flex justify-end">
          <Button disabled={busy} type="button" variant="outline" onClick={() => action(async () => { const value: unknown = JSON.parse(params); if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('参数须为对象'); const next = await plansApi.version(id, plan.current_version, value as Record<string, unknown>, key); setPlan(next); select(next, next.current_version) })}><Save className="mr-1.5 h-4 w-4" />保存为新版本</Button>
        </div>
      </CardContent>
    </Card>
    <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="p-5 pb-4">
        <CardTitle className="flex items-center gap-2 text-base"><FileDiff className="h-4 w-4 text-blue-600" />版本对照</CardTitle>
        <CardDescription>以对照版本为左侧，当前查看的版本为右侧。差异按右减左计算，回撤显示损失幅度。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 p-5 pt-0">
        <div className="flex flex-wrap items-end gap-3">
          <div className="space-y-1.5">
            <Label htmlFor="plan-compare-other" className="text-xs">对照版本</Label>
            <NativeSelect id="plan-compare-other" className="h-9 w-28" value={other} onChange={(event) => setOther(Number(event.target.value))}>
              {plan.versions.map((item) => <option key={item.id} value={item.version}>V{item.version}</option>)}
            </NativeSelect>
          </div>
          <Button type="button" variant="outline" size="sm" disabled={busy || selected === other}
            onClick={() => { setOther(selected); select(plan, other) }}>交换左右</Button>
        </div>
        <PlanComparison key={`${id}-${other}-${selected}-${version?.experiment_id}-${plan.current_version}`}
          id={id} left={other} right={selected} labels={labels} />
      </CardContent>
    </Card>
    <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="p-5 pb-4">
        <CardTitle className="flex items-center gap-2 text-base"><Copy className="h-4 w-4 text-blue-600" />复制方案</CardTitle>
        <CardDescription>以当前版本为起点创建一份独立方案。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 p-5 pt-0">
        <div className="flex flex-wrap items-end gap-3">
          <div className="space-y-1.5">
            <Label htmlFor="plan-copy-name" className="text-xs">新方案名称</Label>
            <Input id="plan-copy-name" className="h-9 w-56" value={copyName} onChange={(event) => setCopyName(event.target.value)} />
          </div>
          <Button type="button" size="sm" className="h-9" disabled={busy || !copyName.trim()} onClick={() => action(async () => { const copy = await plansApi.copy(id, plan.current_version, copyName.trim(), key); setCopyId(copy.id); setKey(newKey()) })}>复制当前版本</Button>
        </div>
        {copyId && <Link href={`/plans/${copyId}`} className="inline-flex text-sm font-medium text-blue-700 hover:underline">查看复制的方案</Link>}
      </CardContent>
    </Card>
    {error && <Notice tone="error" role="alert">{error}</Notice>}
  </div>
}
