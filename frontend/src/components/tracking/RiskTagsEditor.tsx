'use client'

import { useCallback, useEffect, useState } from 'react'
import { Plus, ShieldAlert } from 'lucide-react'
import { kindNames, risk, type RiskKind, type RiskTag } from '@/lib/risk-api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Notice } from '@/components/ui/notice'

export function readRiskTags(value: unknown): RiskTag[] | null {
  if (!value || typeof value !== 'object' || !('items' in value) || !Array.isArray(value.items)) return null
  const tags: RiskTag[] = []
  for (const item of value.items) {
    if (!item || typeof item !== 'object' || typeof item.tag !== 'string' || typeof item.label !== 'string' ||
      !['confirmed_assumption', 'historical_correlation', 'user_stress'].includes(item.kind) ||
      ![true, false, 0, 1].includes(item.confirmed) || !Number.isInteger(item.version) || item.version < 1) return null
    tags.push({ tag: item.tag, label: item.label, kind: item.kind, confirmed: Boolean(item.confirmed), version: item.version })
  }
  return tags
}

export function RiskTagsEditor({ thesisId }: { thesisId: string }) {
  const [items, setItems] = useState<RiskTag[]>([])
  const [tag, setTag] = useState(''), [label, setLabel] = useState(''), [kind, setKind] = useState<RiskKind>('confirmed_assumption'), [error, setError] = useState(''), [loadError, setLoadError] = useState(false)
  const load = useCallback(async () => {
    const result = readRiskTags(await risk.tags(thesisId))
    if (result === null) { setLoadError(true); return }
    setItems(result)
    setLoadError(false)
  }, [thesisId])
  useEffect(() => { load().catch(() => setLoadError(true)) }, [load])
  async function act(fn: () => Promise<unknown>) { try { await fn(); await load(); setError('') } catch { setError('操作失败，请刷新后重试') } }
  return <section className="mt-3 space-y-4 rounded-lg border border-slate-200 bg-slate-50/60 p-4">
    <div className="space-y-1">
      <h2 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900"><ShieldAlert className="h-4 w-4 text-blue-600" />共同风险标签</h2>
      <p className="text-xs text-muted-foreground">候选标签须经确认后才计入组合。</p>
    </div>
    {loadError && <p className="text-sm text-amber-800">无法读取风险标签，请稍后重试。</p>}
    {items.length > 0 && <ul className="space-y-2">
      {items.map(item => <li key={item.tag} className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-slate-200 bg-white px-3 py-2 text-sm">
        <span className="flex min-w-0 flex-wrap items-center gap-2 break-words">
          <span className="font-medium text-slate-900">{item.label}</span>
          <span className="text-xs text-muted-foreground">{kindNames[item.kind]}</span>
          <Badge variant={item.confirmed ? 'success' : 'outline'}>{item.confirmed ? '已确认' : '未确认'}</Badge>
        </span>
        <span className="flex items-center gap-1.5">
          {!item.confirmed && <Button type="button" size="sm" variant="outline" onClick={() => act(() => risk.putTag(thesisId, {...item, confirmed: true}))}>确认</Button>}
          <Button type="button" size="sm" variant="ghost" className="text-slate-500 hover:text-red-700" onClick={() => act(() => risk.removeTag(thesisId, item))}>移除</Button>
        </span>
      </li>)}
    </ul>}
    <div className="grid gap-3 sm:grid-cols-3">
      <div className="space-y-1.5">
        <Label htmlFor="risk-tag-code" className="text-xs">标签代码</Label>
        <Input id="risk-tag-code" className="h-9 bg-white" value={tag} onChange={e => setTag(e.target.value)} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="risk-tag-label" className="text-xs">名称</Label>
        <Input id="risk-tag-label" className="h-9 bg-white" value={label} onChange={e => setLabel(e.target.value)} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="risk-tag-kind" className="text-xs">类型</Label>
        <NativeSelect id="risk-tag-kind" className="h-9 bg-white" value={kind} onChange={e => setKind(e.target.value as RiskKind)}>
          {Object.entries(kindNames).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </NativeSelect>
      </div>
    </div>
    <div className="flex justify-end">
      <Button type="button" size="sm" disabled={!tag.trim() || !label.trim()} onClick={() => act(() => risk.putTag(thesisId, {tag: tag.trim(), label: label.trim(), kind, confirmed: true, version: 0}))}><Plus className="mr-1 h-3.5 w-3.5" />添加并确认</Button>
    </div>
    {error && <Notice tone="error" role="alert">{error}</Notice>}
  </section>
}
