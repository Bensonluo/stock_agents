'use client'

import { useEffect, useState } from 'react'
import { plansApi, type ArchiveChoice } from '@/lib/plans-api'
import { Label } from '@/components/ui/label'
import { NativeSelect } from '@/components/ui/native-select'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'

export function ArchivePicker({ value, choose }: { value: string; choose: (id: string) => void }) {
  const [query, setQuery] = useState('')
  const [offset, setOffset] = useState(0)
  const [page, setPage] = useState<{ items: ArchiveChoice[]; has_more: boolean }>()
  const [error, setError] = useState('')
  useEffect(() => {
    let live = true
    const timer = window.setTimeout(() => {
      plansApi.archives(query, offset)
        .then((result) => { if (live) { setPage(result); setError('') } })
        .catch(() => { if (live) setError('归档列表暂不可用，可通过已有实验编号继续。') })
    }, 180)
    return () => { live = false; window.clearTimeout(timer) }
  }, [query, offset])
  return <div className="space-y-2 text-sm">
    <Label htmlFor="archive-query">按方案名或版本查找归档</Label>
    <Input id="archive-query" value={query} maxLength={120} placeholder="方案名或 V2" onChange={(event) => {
      choose(''); setOffset(0); setQuery(event.target.value); setPage(undefined)
    }} />
    <NativeSelect aria-label="选择已归档的固定实验" value={value} onChange={(e) => choose(e.target.value)}>
      <option value="">选择已归档的固定实验</option>
      {page?.items?.map((item) => <option key={item.plan_id + ':' + item.version} value={item.experiment_id}>
        {item.name} · V{item.version} · {item.start ?? '未知'} 至 {item.end ?? '未知'} · 已归档
      </option>)}
    </NativeSelect>
    {error && <p>{error}</p>}
    {page?.items?.length === 0 && <p>没有符合条件的归档，请先在组合回测中保存输入并存为方案。</p>}
    {(!!offset || page?.has_more) && <div className="flex gap-2">
      <Button variant="outline" size="sm" disabled={!offset} onClick={() => { choose(''); setOffset(offset - 20) }}>上一页</Button>
      <Button variant="outline" size="sm" disabled={!page?.has_more} onClick={() => { choose(''); setOffset(offset + 20) }}>下一页</Button>
    </div>}
  </div>
}
