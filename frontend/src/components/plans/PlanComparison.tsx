'use client'

import { useState } from 'react'
import { plansApi, type PlanComparison as Comparison } from '@/lib/plans-api'
import { pairsReading } from '@/lib/compact-reading'
import { Button } from '@/components/ui/button'
import { Table, TBody, TD, TH, THead, TR } from '@/components/ui/table'

const metricNames: Record<string, string> = {
  total_return: '净收益', max_drawdown: '最大回撤幅度', annualized_turnover: '年化换手率',
  total_friction: '总费用（含滑点和冲击）',
}

function reading(value: string | null, key: string, market?: string, delta = false) {
  if (value == null || value.trim() === '' || !Number.isFinite(Number(value))) return '未知'
  const number = Number(value)
  const sign = delta && number > 0 ? '+' : ''
  if (key === 'total_friction') return sign + number.toFixed(2) + ({ cn: ' 元', us: ' 美元' }[market ?? ''] ?? '')
  return sign + (100 * number).toFixed(4) + (delta ? ' 个百分点' : '%')
}

export function PlanComparison({ id, left, right, labels }: {
  id: string; left: number; right: number; labels: Record<string, string>
}) {
  const [result, setResult] = useState<Comparison>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function compare() {
    setBusy(true)
    setError('')
    try {
      const response = await plansApi.compare(id, left, right)
      if (response.versions && (response.versions[0] !== left || response.versions[1] !== right)) {
        throw new Error('版本已变化，请重新对照。')
      }
      setResult(response)
    } catch (e) {
      setError(e instanceof Error ? e.message : '版本对照失败')
    } finally { setBusy(false) }
  }
  return <div className="space-y-3">
    <Button type="button" size="sm" disabled={busy || left === right} onClick={compare}>比较版本</Button>
    {left === right && <p className="text-sm text-muted-foreground">请选择两个不同版本。</p>}
    {error && <p role="alert">{error}</p>}
    {result && <>
      {result.metrics && <>
        <p role="status" className="text-sm">
          {!result.comparable ? '不可比，' + result.reasons.join('、')
            : result.single_variable ? '可比，唯一变化为' + (labels[result.single_variable] ?? result.single_variable)
              : result.variables.length > 1 ? '多个条件同时变化，不能归因于单一条件。' : '实验条件一致。'}
        </p>
        <Table minWidth="min-w-[540px]">
          <THead><TR><TH>指标</TH><TH>左侧 V{left}</TH><TH>右侧 V{right}</TH><TH>右减左</TH></TR></THead>
          <TBody>
            {Object.entries(result.metrics).map(([key, row]) => <TR key={key}>
              <TD>{metricNames[key] ?? key}</TD>
              <TD>{reading(row.left, key, result.basis[0].market)}</TD>
              <TD>{reading(row.right, key, result.basis[1].market)}</TD>
              <TD>{result.comparable ? reading(row.delta, key, result.basis[1].market, true) : '不可比'}</TD>
            </TR>)}
          </TBody>
        </Table>
        <details className="text-xs text-muted-foreground">
          <summary>实验来源、覆盖区间与成本</summary>
          {result.basis.map((basis, i) => <div className="my-2 space-y-1 break-all" key={result.versions[i]}>
            <p>V{result.versions[i]} · {result.experiment_ids[i] ?? '草稿'} · {basis.start ?? '未知'} 至 {basis.end ?? '未知'} · 基准 {basis.benchmark ?? '未提供'}</p>
            <p>面板 {basis.panel ?? '未知'} · {basis.panel_version ?? '未知'} · 计算版本 {basis.formula?.schema ?? '未知'} · {basis.formula?.revision ?? '未知'}</p>
            <p>费用模型 {pairsReading(basis.cost_model)}</p>
          </div>)}
        </details>
      </>}
      <Table minWidth="min-w-[440px]">
        <THead><TR><TH>字段</TH><TH>V{left}</TH><TH>V{right}</TH></TR></THead>
        <TBody>{Object.entries(result.differences).map(([field, values]) => <TR key={field}>
          <TD>{labels[field] ?? field}</TD>
          <TD>{typeof values.before === 'string' ? values.before : pairsReading(values.before)}</TD>
          <TD>{typeof values.after === 'string' ? values.after : pairsReading(values.after)}</TD>
        </TR>)}</TBody>
      </Table>
    </>}
  </div>
}
