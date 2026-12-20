'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { plansApi, type Plan } from '@/lib/plans-api'

const sourceNames: Record<string, string> = { fixed_combination: '固定组合', walk_forward: '滚动前推', factor: '因子检验' }

export function PlanList() {
  const [plans, setPlans] = useState<Plan[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  useEffect(() => { plansApi.list().then((data) => setPlans(data.items)).catch((err: Error) => setError(err.message)).finally(() => setLoading(false)) }, [])
  if (error) return <p role="alert">{error}</p>
  if (loading) return <p>加载中</p>
  if (!plans.length) return <p>暂无方案。可在组合回测或滚动前推结果中保存。</p>
  return <ul>{plans.map((plan) => <li key={plan.id}>
    <Link href={`/plans/${plan.id}`}>{plan.name}</Link> · 当前 V{plan.current_version} · 市场 {plan.versions[0]?.source?.market ?? '未知'} · 来源 {sourceNames[plan.versions[0]?.source?.kind ?? ''] ?? '未知'}
    <ul>{plan.versions.map((version) => <li key={version.id}>V{version.version} · {version.experiment_id ? '已有本版实验' : '草稿，尚未回测'}</li>)}</ul>
  </li>)}</ul>
}
