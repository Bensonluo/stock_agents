'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { ArrowRight, FolderKanban } from 'lucide-react'
import { plansApi, type Plan } from '@/lib/plans-api'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Notice } from '@/components/ui/notice'
import { PageSkeleton } from '@/components/ui/skeleton'
import { marketZh } from '@/lib/key-vocabulary'
import { useWorkspace } from '@/components/tracking/Workspace'

const sourceNames: Record<string, string> = { fixed_combination: '固定组合', walk_forward: '滚动前推', factor: '因子检验' }

export function PlanList() {
  const [plans, setPlans] = useState<Plan[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const { workspace } = useWorkspace()
  useEffect(() => { plansApi.list().then((data) => setPlans(data.items)).catch((err: Error) => setError(err.message)).finally(() => setLoading(false)) }, [])
  if (error) return <Notice tone="error" role="alert">{error}</Notice>
  if (loading) return <PageSkeleton cards={0} rows={3} />
  // A shelf nothing can be added to carries no invitation to add.
  if (!plans.length) return workspace && !workspace.writable
    ? <EmptyState icon={FolderKanban} title="暂无方案。" description="当前环境不保存个人记录，这里不会出现方案。" action={<Link href="/demo/strategy?from=plans" className="text-sm text-primary underline">查看合成策略示例</Link>} />
    : <EmptyState icon={FolderKanban} title="暂无方案。" description="跑完一次组合回测或滚动前推检验后，可以在结果里保存为方案。" action={<Link href="/quant" className="text-sm font-medium text-blue-700 underline underline-offset-4">去选股策略</Link>} />
  return <Card className="border-slate-200/80 shadow-sm">
    <CardHeader className="p-5 pb-4">
      <CardTitle className="flex items-center gap-2 text-base"><FolderKanban className="h-4 w-4 text-blue-600" />已保存的方案</CardTitle>
      <CardDescription>每个方案保存一个或多个版本，可查看参数、回测业绩与模拟跟踪预览。</CardDescription>
    </CardHeader>
    <CardContent className="p-5 pt-0">
      <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white">
        {plans.map((plan) => <li key={plan.id} className="space-y-2 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Link href={`/plans/${plan.id}`} className="inline-flex items-center gap-1.5 text-sm font-semibold text-blue-700 hover:underline">{plan.name}<ArrowRight className="h-3.5 w-3.5" /></Link>
            <span className="text-xs text-muted-foreground">当前 V{plan.current_version} · 市场 {marketZh(plan.versions[0]?.source?.market) ?? '未知'} · 来源 {sourceNames[plan.versions[0]?.source?.kind ?? ''] ?? '未知'}</span>
          </div>
          <ul className="flex flex-wrap gap-1.5">
            {plan.versions.map((version) => <li key={version.id} className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs text-slate-600">V{version.version} · {version.experiment_id ? '已有本版实验' : '草稿，尚未回测'}</li>)}
          </ul>
        </li>)}
      </ul>
    </CardContent>
  </Card>
}
