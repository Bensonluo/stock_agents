'use client'

import { useState } from 'react'
import Link from 'next/link'
import { newKey, plansApi } from '@/lib/plans-api'

export function SavePlan({ experimentId, candidate }: { experimentId: string | null | undefined; candidate?: string }) {
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const [id, setId] = useState('')
  const [key] = useState(newKey)
  if (!experimentId) return null
  if (id) return <Link href={`/plans/${id}`}>查看已保存的方案</Link>
  if (!editing) return <button type="button" onClick={() => setEditing(true)}>{candidate ? '从该候选新建方案并重新回测' : '保存为方案'}</button>
  return <div>
    <label>方案名称 <input value={name} onChange={(event) => setName(event.target.value)} /></label>
    <button type="button" disabled={!name.trim()} onClick={async () => {
      try { const plan = await plansApi.create(name.trim(), experimentId, candidate, key); setId(plan.id) }
      catch (err) { setError(err instanceof Error ? err.message : '保存失败') }
    }}>确认保存</button>
    {candidate && <p>前推拼接结果不是此方案的业绩，需要重新回测。固定组合使用组合回测的分配和风险规则，可能不同于前推候选，请核对参数。</p>}
    {error && <p role="alert">{error}</p>}
  </div>
}
