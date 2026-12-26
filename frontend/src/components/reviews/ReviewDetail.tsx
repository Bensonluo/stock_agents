'use client'

import { useEffect, useState } from 'react'
import { NotebookPen } from 'lucide-react'
import { reviews, type Dimension, type Reconciliation, type ReviewDetail as Detail } from '@/lib/reviews-api'
import { reviewZh } from '@/lib/reviews-zh'
import { rawReading, readingCondition, readingPhrase, readingUnit, readingValue, readingWindow } from '@/lib/review-reading'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Notice } from '@/components/ui/notice'
import { PageSkeleton } from '@/components/ui/skeleton'
import { ExecutionReview } from './ExecutionReview'

function Reading({ name, reading }: { name: string; reading: Dimension }) {
  const unit = readingUnit(reading)
  const condition = readingCondition(reading)
  const formattedValue = readingValue(reading.value, unit)
  const formattedDifference = readingValue(reading.difference, unit, true)
  const window = reading.window == null ? null : readingWindow(reading.window)
  const raw: Record<string, unknown> = {}
  if (reading.value != null && formattedValue !== rawReading(reading.value)) raw.value = reading.value
  if (reading.difference != null && formattedDifference !== rawReading(reading.difference)) raw.difference = reading.difference
  if (condition) {
    if (reading.rule_version != null) raw.rule_version = reading.rule_version
    if (reading.benchmark != null) raw.benchmark = reading.benchmark
    if (reading.evidence != null) raw.evidence = reading.evidence
  }
  if (reading.window != null && window !== rawReading(reading.window)) raw.window = reading.window
  return <section className="min-w-0 rounded-xl border border-slate-200 bg-white p-4 break-words shadow-sm">
    <h2 className="mb-2 text-sm font-semibold text-slate-900">{name}</h2>
    <div className="space-y-1 text-sm text-slate-700">
      <p>{reviewZh(reading.status)} · {reviewZh(reading.reason)}</p>
      {typeof reading.outcome === 'string' && <p>{reviewZh(reading.outcome)}</p>}
      {typeof reading.correct === 'boolean' && <p>{reading.correct ? '方向命中' : '方向未命中'}</p>}
      {typeof reading.excess_return === 'string' && <p>相对收益：{(Number(reading.excess_return) * 100).toFixed(2)} 个百分点</p>}
      {reading.value != null && <p>证据值：{formattedValue}</p>}
      {reading.difference != null && <p>与条件的差：{formattedDifference}</p>}
      {reading.statement != null && <p>保存的理由：{rawReading(reading.statement)}</p>}
      {Array.isArray(reading.counter_evidence) && <p>未采纳的反例：{reading.counter_evidence.join('；') || '暂无'}</p>}
      {condition && <p>条件：{condition}</p>}
      {reading.rule_version != null && (!condition || typeof reading.rule_version !== 'object') && <p>条件版本：{rawReading(reading.rule_version)} · 理由版本：{rawReading(reading.thesis_version)}</p>}
      {condition && typeof reading.rule_version === 'object' && reading.thesis_version != null && <p>理由版本：{rawReading(reading.thesis_version)}</p>}
      {reading.retrospective === true && <p>按修订条件回看，不是事前验证。</p>}
      {reading.scope != null && <p>实验范围：{readingPhrase(reading.scope)}</p>}
      {reading.metrics != null && <p>实验指标：{readingPhrase(reading.metrics)}</p>}
      {!condition && <p>基准：{readingPhrase(reading.benchmark)}</p>}
      {window != null && <p>观察期：{window}</p>}
      <p>数据质量：{reviewZh(reading.data_quality)}</p><p>样本数：{reading.sample_count}</p>
    </div>
    {Object.keys(raw).length > 0 && <details className="mt-2 rounded-md border border-slate-200 bg-slate-50/70">
      <summary className="cursor-pointer px-2.5 py-1.5 text-xs font-medium text-slate-500 hover:text-slate-700">查看原始值</summary>
      <pre className="overflow-x-auto px-2.5 pb-2.5 text-xs whitespace-pre-wrap break-all text-slate-600">{JSON.stringify(raw, null, 2)}</pre>
    </details>}
  </section>
}
export function ReviewDetail({ checkId }: { checkId: string }) {
  const [data, setData] = useState<Detail | null>(null)
  const [error, setError] = useState('')
  const [version, setVersion] = useState<'visible_then' | 'as_corrected'>('visible_then')
  useEffect(() => { reviews.detail(checkId).then(setData).catch(() => setError('加载复查失败')) }, [checkId])
  if (error) return <Notice tone="error" role="alert">{error}</Notice>
  if (!data) return <PageSkeleton cards={2} rows={3} label="正在加载复查…" />
  return <div className="min-w-0 space-y-5">
    <header className="flex flex-wrap items-start justify-between gap-4">
      <div className="flex items-start gap-4">
        <div className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-600 to-indigo-600 shadow-lg shadow-blue-600/20">
          <NotebookPen className="h-5 w-5 text-white" />
        </div>
        <div className="space-y-1.5">
          <p className="text-xs font-medium tracking-widest text-blue-700">复盘</p>
          <h1 className="text-2xl font-bold tracking-tight md:text-3xl">个股复盘 · {data.symbol}</h1>
        </div>
      </div>
      <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 shadow-sm">
        <Label htmlFor="review-version" className="text-xs text-muted-foreground">版本读法</Label>
        <NativeSelect id="review-version" className="h-8 w-28 border-0 shadow-none" value={version} onChange={e => setVersion(e.target.value as typeof version)}>
          <option value="visible_then">当时可见</option>
          <option value="as_corrected">更正后</option>
        </NativeSelect>
      </div>
    </header>
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
      <Reading name="经营理由" reading={data.readings[version]} />
      <Reading name="方向" reading={data.version_dimensions?.[version].direction ?? data.dimensions.direction} />
      <Reading name="相对表现" reading={data.version_dimensions?.[version].relative ?? data.dimensions.relative} />
      <Reading name="策略" reading={data.dimensions.strategy} />
      <Reading name="执行" reading={data.dimensions.execution} />
    </div>
    {typeof data.dimensions.execution.account_id === 'string' && <ExecutionReview accountId={data.dimensions.execution.account_id} version={version} initial={data.dimensions.execution.reconciliation as Reconciliation | undefined} />}
    <Card className="border-slate-200/80 shadow-sm">
      <CardHeader className="p-4 pb-2"><p className="text-xs text-muted-foreground">说明</p></CardHeader>
      <CardContent className="p-4 pt-0"><p className="text-sm text-slate-700">方向与相对表现不代表个人成交收益。</p></CardContent>
    </Card>
  </div>
}
