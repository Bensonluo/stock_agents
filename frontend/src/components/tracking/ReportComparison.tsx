'use client'

import Link from 'next/link'
import { useRef, useState } from 'react'
import { request } from '@/lib/research-api'
import { Button } from '@/components/ui/button'
import { actionZh } from '@/lib/key-vocabulary'

type Reading = {
  period: string | null
  value: number
  unit: string
  currency?: string
  source: string
  source_ref: string
  as_of: string
  basis?: string
  scope?: string
  formula_version?: string
}
type Side = { thread_id: string; at: string; action: string | null }
type Row = {
  name: string
  before: Reading | null
  after: Reading | null
  change: string
  difference: string | null
}
type Comparison = {
  before: Side | null
  after: Side
  options: Side[]
  rows: Row[]
  reason?: string
  truncated: boolean
}
function Observation({ data }: { data: Reading | null }) {
  if (!data) return <span className="text-slate-500">缺少读数</span>
  const percent = data.unit === 'ratio'
  const amount = (data.value * (percent ? 100 : 1)).toLocaleString('zh-CN', { maximumFractionDigits: 5 })
  return (
    <details>
      <summary className="cursor-pointer text-blue-800">
        {amount}
        {percent || data.unit === 'percent' ? '%' : data.unit === 'multiple' ? ' 倍' : data.unit} ·{' '}
        {data.period || data.as_of.slice(0, 10)}
      </summary>
      <p className="break-all text-xs">
        {[data.source, data.source_ref, data.as_of, data.currency, data.scope, data.basis, data.formula_version]
          .filter(Boolean)
          .join(' · ')}
      </p>
    </details>
  )
}

export function ReportComparison({ threadId, symbol }: { threadId: string; symbol: string }) {
  return <Compare key={JSON.stringify([threadId, symbol])} threadId={threadId} symbol={symbol} />
}
function Compare({ threadId, symbol }: { threadId: string; symbol: string }) {
  const [result, setResult] = useState<Comparison | null>(null)
  const [error, setError] = useState(false)
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const serial = useRef(0)
  async function load(from?: string) {
    const id = ++serial.current
    setError(false)
    setBusy(true)
    const query = new URLSearchParams({ to: threadId, symbol })
    if (from) query.set('from', from)
    try {
      const response = await request<Comparison>('/research/reports/compare?' + query)
      if (id === serial.current) setResult(response)
    } catch {
      if (id === serial.current) setError(true)
    } finally {
      if (id === serial.current) setBusy(false)
    }
  }
  const row = (r: Row) => (
    <li className="space-y-1 border-t py-2" key={r.name}>
      <strong>{r.name}</strong> · {r.change} {r.difference}
      <div className="flex flex-wrap items-start gap-2">
        <Observation data={r.before} />
        <span>→</span>
        <Observation data={r.after} />
      </div>
    </li>
  )
  return (
    <div className="min-w-0 py-1 text-sm print:hidden" onClick={(e) => e.stopPropagation()}>
      <button
        type="button"
        aria-expanded={open}
        className="rounded font-medium text-blue-700 underline-offset-4 hover:underline"
        onClick={() => {
          if (!open && !result) void load()
          setOpen(!open)
        }}
      >
        {open ? '收起对照' : '与上次比较'} · {symbol}
      </button>
      {open && (
        <div className="mt-2 space-y-3 rounded-lg border bg-white p-3 text-slate-700">
          {busy && <p role="status">正在核对两份归档…</p>}
          {error && (
            <p role="alert">
              无法读取所选归档。
              <Button size="sm" variant="outline" onClick={() => load()}>
                重新匹配
              </Button>
            </p>
          )}
          {!error && !busy && result && (
            <>
              {result.reason && <p>{result.reason}</p>}
              {result.before && (
                <>
                  <label className="block">
                    选择较早的报告
                    <select
                      aria-label="选择较早的报告"
                      className="mt-1 block w-full min-w-0 rounded border p-2"
                      value={result.before.thread_id}
                      onChange={(e) => load(e.target.value)}
                    >
                      {result.options.map((r, i) => (
                        <option key={r.thread_id} value={r.thread_id}>
                          {r.at} · 第 {i + 1} 份
                        </option>
                      ))}
                    </select>
                  </label>
                  <p>
                    当时判断 ·{' '}
                    {[result.before, result.after].map((side, i) => (
                      <span key={side.thread_id}>
                        {i === 1 ? ' → ' : ''}
                        <Link
                          href={'/result?thread_id=' + encodeURIComponent(side.thread_id)}
                          className="text-blue-700 underline"
                        >
                          {side.at.slice(0, 10)} {side.action ? actionZh(side.action) : '未提供'}
                        </Link>
                      </span>
                    ))}
                  </p>
                  <ul>{result.rows.slice(0, 3).map(row)}</ul>
                  {result.rows.length > 3 && (
                    <details>
                      <summary className="cursor-pointer">更多指标</summary>
                      <ul>{result.rows.slice(3).map(row)}</ul>
                    </details>
                  )}
                </>
              )}
              {result.truncated && <p>只在最近 200 份同标的归档中匹配。</p>}
            </>
          )}
        </div>
      )}
    </div>
  )
}
