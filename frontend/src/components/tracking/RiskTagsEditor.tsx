'use client'

import { useCallback, useEffect, useState } from 'react'
import { kindNames, risk, type RiskKind, type RiskTag } from '@/lib/risk-api'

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
  return <section><h2>共同风险标签</h2><p>候选标签须经确认后才计入组合。</p>{loadError && <p>无法读取风险标签，请稍后重试。</p>}
    {items.map(item => <p key={item.tag}>{item.label} · {kindNames[item.kind]} · {item.confirmed ? '已确认' : '未确认'} {!item.confirmed && <button onClick={() => act(() => risk.putTag(thesisId, {...item, confirmed: true}))}>确认</button>} <button onClick={() => act(() => risk.removeTag(thesisId, item))}>移除</button></p>)}
    <label>标签代码 <input className="border" value={tag} onChange={e => setTag(e.target.value)} /></label><label>名称 <input className="border" value={label} onChange={e => setLabel(e.target.value)} /></label><label>类型 <select value={kind} onChange={e => setKind(e.target.value as RiskKind)}>{Object.entries(kindNames).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></label>
    <button disabled={!tag.trim() || !label.trim()} onClick={() => act(() => risk.putTag(thesisId, {tag: tag.trim(), label: label.trim(), kind, confirmed: true, version: 0}))}>添加并确认</button>{error && <p role="alert">{error}</p>}
  </section>
}
