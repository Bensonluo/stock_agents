'use client'

import { useId, useState } from 'react'
import Link from 'next/link'
import { Save } from 'lucide-react'
import { newKey, plansApi } from '@/lib/plans-api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Notice } from '@/components/ui/notice'

export function SavePlan({ experimentId, candidate, factor }: { experimentId: string | null | undefined; candidate?: string; factor?: boolean }) {
  const nameInputId = useId()
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const [id, setId] = useState('')
  const [key] = useState(newKey)
  if (!experimentId) return null
  if (id) return <div className="flex flex-wrap gap-3"><Link href={`/plans/${id}`} className="inline-flex items-center gap-1.5 text-sm font-medium text-blue-700 hover:underline"><Save className="h-4 w-4" />查看已保存的方案</Link>{!candidate && <Link className="text-sm text-primary underline" href={`/plans/${id}`}>按账户条件预览</Link>}</div>
  if (!editing) return <Button type="button" variant="outline" size="sm" onClick={() => setEditing(true)}><Save className="mr-1.5 h-3.5 w-3.5" />{factor ? '将该因子保存为固定草稿' : candidate ? '从该候选新建方案并重新回测' : '保存为方案'}</Button>
  return <div className="space-y-3 rounded-lg border border-slate-200 bg-slate-50/60 p-4">
    <div className="flex flex-wrap items-end gap-3">
      <div className="space-y-1.5">
        <Label htmlFor={nameInputId} className="text-xs">方案名称</Label>
        <Input id={nameInputId} className="h-9 w-56 bg-white" value={name} onChange={(event) => setName(event.target.value)} />
      </div>
      <Button type="button" size="sm" className="h-9" disabled={!name.trim()} onClick={async () => {
        try { const plan = await plansApi.create(name.trim(), experimentId, candidate, key); setId(plan.id) }
        catch (err) { setError(err instanceof Error ? err.message : '保存失败') }
      }}>确认保存</Button>
    </div>
    {factor && <p className="text-sm">仅保存单因子规则，需重新回测，暂不支持模拟绑定。</p>}
    {candidate && !factor && <p className="text-xs leading-relaxed text-amber-800">前推拼接结果不是此方案的业绩，需要重新回测。固定组合使用组合回测的分配和风险规则，可能不同于前推候选，请核对参数。</p>}
    {error && <Notice tone="error" role="alert">{error}</Notice>}
  </div>
}
