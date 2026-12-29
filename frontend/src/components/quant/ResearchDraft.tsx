'use client'

import type { QuantCatalog } from '@/lib/quant-api'
import { parseSymbols } from './format'
import { createContext, useContext, useLayoutEffect, useRef, useState } from 'react'

type Tab = 'backtest' | 'walkforward' | 'factors'
type Draft = {
  universe: string
  customSymbols: string
  period: '6mo' | '1y' | '2y' | '5y'
  rebalanceFreq?: 'daily' | 'weekly' | 'biweekly' | 'monthly'
  initialCash?: string
  impactCoeff?: string
  turnoverDeadband?: string
  minTrade?: string
  cashBuffer?: string
  fitTargetToCapital?: boolean
  strategies?: string[]
  exportInputs?: boolean
}
type Panel = { draft: Draft; apply: (draft: Draft) => void }
const names = { backtest: '组合回测', walkforward: '滚动前推', factors: '因子检验' }
type Registry = Partial<Record<Tab, Panel>>
export const ResearchDraft = createContext<{
  panels: { current: Registry }
  transfer: (draft: Draft) => void
} | null>(null)

export function useResearchTabs() {
  const panels = useRef<Registry>({})
  const visited = useRef(new Set<Tab>(['backtest']))
  const [active, setActive] = useState<Tab>('backtest')
  const [sources, setSources] = useState<Partial<Record<Tab, string>>>({})
  function open(target: Tab, submitted?: Draft) {
    const source = submitted ?? panels.current[active]?.draft
    if (source && (submitted || !visited.current.has(target))) {
      if (visited.current.has(target) && !window.confirm('将用这次回测提交的股票范围、区间、调仓、资金、成本和策略候选覆盖前推草稿对应的字段。保留前推窗口设置，继续吗？')) return
      panels.current[target]?.apply(source)
      setSources((old) => ({ ...old, [target]: names[active] + (submitted ? '已提交条件' : '草稿') }))
    }
    visited.current.add(target)
    setActive(target)
  }
  const context = { panels, transfer: (draft: Draft) => open('walkforward', draft) }
  return {
    active, context, change: (next: string) => open(next as Tab),
    source: sources[active],
  }
}

// Mounted panels retain their own result and pending request. The input key includes
// panel-only fields as well as shared conditions. Never publish a superseded response.
export function useResearchRun<T>(tab: Tab, draft: Draft, apply: Panel['apply'], local: unknown[]) {
  const context = useContext(ResearchDraft)
  useLayoutEffect(() => {
    if (!context) return
    context.panels.current[tab] = { draft, apply }
    return () => { delete context.panels.current[tab] }
  })
  const key = JSON.stringify([draft, local])
  const sequence = useRef(0)
  const [pending, setPending] = useState<string>()
  const [failure, setFailure] = useState<{ key: string; message: string }>()
  const [last, setLast] = useState<{ key: string; draft: Draft; response: T; id: number }>()
  const loading = pending === key
  function setError(message: string) { setFailure({ key, message }) }
  async function run(request: () => Promise<T>, fallback: string) {
    if (loading) return
    const id = ++sequence.current
    setPending(key)
    setFailure(undefined)
    try {
      const response = await request()
      if (id === sequence.current) setLast({ key, draft, response, id })
    } catch (error) {
      if (id === sequence.current) setError(error instanceof Error ? error.message : fallback)
    } finally {
      if (id === sequence.current) setPending(undefined)
    }
  }
  return {
    run, loading, setError, error: failure?.key === key ? failure.message : null,
    result: last?.response, resultKey: last?.id, submitted: last?.draft,
    transfer: context && last ? () => context.transfer(last.draft) : undefined,
    notice: pending && !loading ? '上次提交仍在运行，当前草稿已更改。'
      : last && last.key !== key ? '以下是上次结果，当前草稿已更改。重新运行才会更新结果。' : null,
  }
}

export function draftCurrency(symbols: string[], market?: string | null) {
  const units: Record<string, string> = { cn: '人民币', us: '美元', hk: '港元' }
  const kinds = new Set(symbols.map((symbol) => {
    if (/^\d{6}$/.test(symbol)) return 'cn'
    if (/^(0\d{3,4}|\d{4,5}\.HK)$/.test(symbol)) return 'hk'
    return 'us'
  }))
  if (kinds.size > 1) return '跨市场，未换汇'
  return units[kinds.values().next().value ?? market ?? 'us'] ?? '币种未知'
}

export function SubmittedConditions({ draft, catalog, market }: {
  draft: Draft; catalog: QuantCatalog; market: string
}) {
  const selected = catalog.universes[draft.universe] ?? catalog.index_universes?.[draft.universe]
  const symbols = parseSymbols(draft.customSymbols)
  const scope = symbols.length ? symbols.join('、') : selected?.name_zh ?? selected?.name ?? draft.universe
  const frequency = { daily: '每日', weekly: '每周', biweekly: '双周', monthly: '每月' }
  return <div className="break-words rounded-lg bg-muted px-4 py-3 text-sm">
    <p>本次提交 · {scope} · {draft.period} · {draft.rebalanceFreq && frequency[draft.rebalanceFreq]}调仓</p>
    <p className="text-muted-foreground">
      {draft.initialCash} {draftCurrency([], market)} · 冲击系数 {draft.impactCoeff} · 换手死区 {Number(draft.turnoverDeadband) * 100}%
      {' · '}最低金额 {draft.minTrade} · 现金缓冲 {Number(draft.cashBuffer) * 100}% · 资金适配{draft.fitTargetToCapital ? '开启' : '关闭'}
    </p>
  </div>
}
