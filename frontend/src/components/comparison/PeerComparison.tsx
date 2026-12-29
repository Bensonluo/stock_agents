'use client'

import { useState } from 'react'
import type { Reading } from '@/components/result/report-reading'
import { marketFor } from '@/lib/research-api'

type Dict = Record<string, unknown>
const obj = (value: unknown): Dict =>
  value && typeof value === 'object' && !Array.isArray(value) ? (value as Dict) : {}
const str = (value: unknown) => (typeof value === 'string' ? value.trim() : '')
const rows = [
  ['roe', '经营质量 · 净资产收益率'],
  ['revenue_growth', '增长 · 收入增速'],
  ['pe_ratio', '估值 · 市盈率'],
  ['volatility_annualized', '风险 · 年化波动率'],
]
type Observation = {
  ref: string
  source: string
  date: string
  label: string
  unit: string
  currency: string
  period: string
  basis: string
  scope: string
  window: string
  estimate: boolean
}
function read(records: unknown, quote: Dict, symbol: string, name: string): Observation | string {
  const candidates = (Array.isArray(records) ? records : []).map(obj).filter((x) => x.name === name)
  const valid = candidates
    .filter((x) => {
      const parts = str(x.metric_id).split('.')
      const date = str(x.as_of).slice(0, 10)
      return (
        parts.length >= 4 &&
        parts.slice(0, -3).join('.') === symbol &&
        !!parts.at(-3) &&
        parts.at(-2) === name &&
        parts.at(-1) === date &&
        Number.isFinite(Date.parse(str(x.as_of))) &&
        (!x.symbol || x.symbol === symbol) &&
        !!str(x.source) &&
        !/^(unknown|section|data_availability|未知)$/i.test(str(x.source)) &&
        !str(x.source_ref).startsWith('#')
      )
    })
    .sort((a, b) => str(b.as_of).localeCompare(str(a.as_of)))
  const first = valid[0]
  if (!first) return candidates.length ? '出处或标的不符' : '未提供'
  const params = obj(first.params)
  const unit = str(first.unit)
  const value = first.value
  if (
    first.quality === 'conflict' ||
    valid.some((v) => v.as_of === first.as_of && (v.value !== value || v.unit !== unit))
  )
    return '来源冲突'
  if (first.quality === 'stale') return '数据已过期'
  if (
    !['verified', 'estimated'].includes(str(first.quality)) ||
    typeof value !== 'number' ||
    !Number.isFinite(value)
  )
    return '数据未核验'
  if (name === 'pe_ratio' ? unit !== 'multiple' : !['ratio', 'percent', '%'].includes(unit)) return '单位不明确'
  const window = params.window ?? params.window_days ?? params.lookback
  const multiplier = unit === 'ratio' ? 100 : 1
  return {
    ref: str(first.source_ref) || str(first.metric_id),
    source: str(first.source),
    date: str(first.as_of).slice(0, 10),
    label:
      (value * multiplier).toLocaleString('zh-CN', { maximumFractionDigits: 4 }) +
      (unit === 'multiple' ? ' 倍' : '%'),
    currency: str(params.currency) || str(first.currency) || str(quote.currency),
    unit,
    estimate: first.quality === 'estimated',
    period: str(params.period) || str(params.report_period) || str(first.period),
    basis: str(params.basis) || str(params.definition) || (params.component ? '' : str(first.formula)),
    scope: [
      params.scope ?? first.scope,
      params.period_type ?? first.period_type,
      params.formula_version ?? first.formula_version,
    ]
      .map(str)
      .filter(Boolean)
      .join(' · '),
    window: typeof window === 'number' ? String(window) : str(window),
  }
}

function reason(metric: string, values: (Observation | string)[]) {
  const valid = values.filter((v): v is Observation => typeof v !== 'string')
  if (valid.length < 2) return '可核对的读数不足两项'
  const differs = (key: keyof Observation) => new Set(valid.map((v) => v[key])).size > 1
  const gaps = []
  if (differs('unit')) gaps.push('单位不同')
  if (differs('currency')) gaps.push('币种不一致或未知')
  if (differs('basis') || differs('scope')) gaps.push('计算口径不同')
  if (metric === 'volatility_annualized') {
    if (differs('window')) gaps.push('风险窗口不同')
    else if (!valid[0].window) gaps.push('缺少风险窗口')
  } else if (metric === 'pe_ratio') {
    if (valid.some((v) => !v.basis)) gaps.push('估值定义未提供')
  } else if (valid.some((v) => !v.period)) gaps.push('报告期未知')
  if (differs('period')) gaps.push('报告期不同')
  if (differs('date') && ['volatility_annualized', 'pe_ratio'].includes(metric)) gaps.push('观察日不同')
  if (differs('estimate')) gaps.push('估算值与观测值混用')
  return gaps.join('、')
}

export function PeerComparison({ report, reading }: { report: unknown; reading?: Reading }) {
  const sections = obj(obj(report).sections)
  const raw = obj(sections.evidence_index)
  // A blocked, stale or future observation excluded from the brief cannot reappear here.
  const index: Dict = {}
  for (const [symbol, entries] of Object.entries(raw)) {
    const item = reading?.by_symbol[symbol]
    if (reading && (!item || !item.available || item.audit === 'blocked')) continue
    const allowed = new Set(item?.evidence.map((e) => e.ref))
    index[symbol] = !reading
      ? entries
      : Array.isArray(entries)
        ? entries.filter((e) => allowed.has(str(obj(e).metric_id)))
        : []
  }
  const quotes = obj(obj(sections.overview).market_summary)
  const symbols = Array.from(
    new Set([
      ...Object.keys(quotes),
      ...Object.keys(index),
      ...Object.keys(obj(obj(sections.recommendations).by_symbol)),
    ]),
  )
  if (reading) {
    const visible = symbols.filter((s) => reading.by_symbol[s]?.available)
    if (visible.length < 2) return null
    return <Comparison key={reading.version} symbols={visible} index={index} quotes={quotes} />
  }
  if (symbols.length < 2) return null
  return <Comparison key={JSON.stringify(symbols)} symbols={symbols} index={index} quotes={quotes} />
}
function Comparison({ symbols, index, quotes }: { symbols: string[]; index: Dict; quotes: Dict }) {
  const market = (s: string) => str(obj(quotes[s]).market).toUpperCase() || marketFor(s)
  const [selected, setSelected] = useState(() =>
    symbols.filter((s) => market(s) === market(symbols[0])).slice(0, 2),
  )
  const [warning, setWarning] = useState('')
  function toggle(symbol: string) {
    setWarning('')
    if (selected.includes(symbol)) return setSelected(selected.filter((s) => s !== symbol))
    if (selected.length >= 5) return setWarning('最多对照 5 家，请先缩小范围。')
    if (selected.length && market(selected[0]) !== market(symbol))
      return setWarning('仅支持同一市场，请先取消其他市场的选择。')
    setSelected([...selected, symbol])
  }
  return (
    <details className="my-3 min-w-0 rounded-xl border bg-white p-4 text-sm print:hidden">
      <summary className="cursor-pointer font-medium text-blue-800">
        同市场公司对照 · 已选 {selected.length} 家
      </summary>
      <fieldset className="mt-4 flex flex-wrap gap-3">
        <legend>从本次报告中选 2 至 5 家公司</legend>
        {symbols.map((s) => (
          <label key={s} className="mt-2 flex items-center gap-1">
            <input type="checkbox" checked={selected.includes(s)} onChange={() => toggle(s)} />
            {s} · {market(s)}
          </label>
        ))}
      </fieldset>
      {warning && (
        <p className="mt-2 text-amber-800" role="alert">
          {warning}
        </p>
      )}
      {selected.length < 2 ? (
        <p className="mt-3">单家公司可查看与上次报告的变化。</p>
      ) : (
        <>
          <p className="my-3 text-xs text-slate-600">
            行业差异会影响估值。展开读数核对出处，口径不一致时请单独阅读。
          </p>
          <div className="max-w-full overflow-x-auto">
            <table className="w-full text-left">
              <thead>
                <tr>
                  <th className="min-w-36 p-2">指标</th>
                  {selected.map((s) => (
                    <th className="min-w-32 p-2" key={s}>
                      {s}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map(([metric, label]) => {
                  const values = selected.map((s) => read(index[s], obj(quotes[s]), s, metric))
                  const issue = reason(metric, values)
                  return (
                    <tr key={metric} className="border-t align-top">
                      <th scope="row" className="max-w-52 p-2 font-medium">
                        {label}
                        {issue && <p className="mt-1 text-xs text-amber-800">不可直接比较 · {issue}</p>}
                      </th>
                      {values.map((value, i) => (
                        <td key={selected[i]} className="p-2 tabular-nums">
                          {typeof value === 'string' ? (
                            value
                          ) : (
                            <details>
                              <summary className="cursor-pointer text-blue-700">
                                {value.label}
                                {value.estimate ? '（估算）' : ''}
                              </summary>
                              <p className="mt-1 max-w-56 break-all text-xs leading-5">
                                {[
                                  value.date,
                                  value.period,
                                  value.currency,
                                  value.basis,
                                  value.scope,
                                  value.window && '窗口 ' + value.window,
                                  value.source,
                                  value.ref,
                                ]
                                  .filter(Boolean)
                                  .join(' · ')}
                              </p>
                            </details>
                          )}
                        </td>
                      ))}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </details>
  )
}
