'use client'

import { useEffect, useState } from 'react'
import { reviews, type Dimension, type Reconciliation, type ReviewDetail as Detail } from '@/lib/reviews-api'
import { reviewZh } from '@/lib/reviews-zh'
import { rawReading, readingCondition, readingPhrase, readingUnit, readingValue, readingWindow } from '@/lib/review-reading'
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
  return <section className="min-w-0 rounded border p-3 break-words"><h2 className="font-semibold">{name}</h2>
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
    {Object.keys(raw).length > 0 && <details><summary>查看原始值</summary><pre className="whitespace-pre-wrap break-all">{JSON.stringify(raw, null, 2)}</pre></details>}
  </section>
}
export function ReviewDetail({ checkId }: { checkId: string }) {
  const [data, setData] = useState<Detail | null>(null)
  const [error, setError] = useState('')
  const [version, setVersion] = useState<'visible_then' | 'as_corrected'>('visible_then')
  useEffect(() => { reviews.detail(checkId).then(setData).catch(() => setError('加载复查失败')) }, [checkId])
  if (error) return <p role="alert">{error}</p>
  if (!data) return <p>正在加载复查</p>
  return <><h1 className="text-2xl font-bold">个股复盘 · {data.symbol}</h1><label>版本读法 <select value={version} onChange={e => setVersion(e.target.value as typeof version)}><option value="visible_then">当时可见</option><option value="as_corrected">更正后</option></select></label>
    <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3"><Reading name="经营理由" reading={data.readings[version]} /><Reading name="方向" reading={data.version_dimensions?.[version].direction ?? data.dimensions.direction} /><Reading name="相对表现" reading={data.version_dimensions?.[version].relative ?? data.dimensions.relative} /><Reading name="策略" reading={data.dimensions.strategy} /><Reading name="执行" reading={data.dimensions.execution} /></div>
    {typeof data.dimensions.execution.account_id === 'string' && <ExecutionReview accountId={data.dimensions.execution.account_id} version={version} initial={data.dimensions.execution.reconciliation as Reconciliation | undefined} />}
    <p>方向与相对表现不代表个人成交收益。</p></>
}
