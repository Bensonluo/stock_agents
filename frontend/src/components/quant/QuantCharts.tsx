'use client'
import { keyAsName, type SleeveNamer } from '@/lib/sleeve-names'

import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { EquityPoint } from '@/lib/quant-api'
import { ScrollRegion } from '@/components/ui/scroll-region'

// Validated CVD-safe categorical palette (OKLab adjacent CVD dE >= 11.8, normal dE >= 23.8).
// Fixed slot ordering — never cycled; always paired with explicit legends and data tables.
export const QUANT_SERIES_COLORS = ['#257de0', '#f47230', '#00b894', '#f2a600'] as const

export const TOOLTIP_STYLE = {
  backgroundColor: 'hsl(var(--card))',
  border: '1px solid hsl(var(--border))',
  borderRadius: '0.5rem',
  fontSize: '12px',
  color: 'hsl(var(--foreground))',
}

/**
 * A value in thousands, with as many decimals as the chart's range leaves room for: over a
 * wide range `1000k` tells the ticks apart, over a narrow one they would all read alike.
 */
export function thousandsTick(value: number, range: number): string {
  const decimals = Number.isFinite(range) && range > 0
    ? Math.min(2, Math.max(0, Math.ceil(Math.log10(10000 / range))))
    : 0
  return `${(value / 1000).toFixed(decimals)}k`
}

export function EquityBenchmarkChart({
  data,
  title = '组合净值与基准',
}: {
  data: Array<{ date: string; equity: number; benchmark?: number }>
  title?: string
}) {
  if (!data.length) return null
  const hasBenchmark = data.some((d) => typeof d.benchmark === 'number')
  const levels = data.flatMap((d) => [d.equity, d.benchmark]).filter((v): v is number => typeof v === 'number')
  const levelRange = Math.max(...levels) - Math.min(...levels)

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h3 className="shrink-0 text-sm font-semibold text-foreground">{title}</h3>
        <span className="min-w-0 flex-1 text-xs text-muted-foreground">单轴净值(基础货币)</span>
      </div>
      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 12, left: 4, bottom: 4 }}>
            <CartesianGrid vertical={false} strokeDasharray="3 3" stroke="hsl(var(--border))" />
            <XAxis dataKey="date" tick={{ fontSize: 11 }} minTickGap={36} stroke="hsl(var(--muted-foreground))" />
            <YAxis
              domain={['auto', 'auto']}
              tick={{ fontSize: 11 }}
              stroke="hsl(var(--muted-foreground))"
              tickFormatter={(v: number) => thousandsTick(v, levelRange)}
              width={56}
            />
            <Tooltip
              contentStyle={TOOLTIP_STYLE}
              formatter={(value: number, name: string) => [
                value.toLocaleString(undefined, { maximumFractionDigits: 2 }),
                name,
              ]}
            />
            {hasBenchmark && (
              <Legend
                wrapperStyle={{ fontSize: '12px' }}
                formatter={(value: string) => <span className="text-foreground">{value}</span>}
              />
            )}
            <Line
              type="monotone"
              dataKey="equity"
              name="组合"
              stroke={QUANT_SERIES_COLORS[0]}
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 5 }}
            />
            {hasBenchmark && (
              <Line
                type="monotone"
                dataKey="benchmark"
                name="基准"
                stroke={QUANT_SERIES_COLORS[1]}
                strokeWidth={2}
                strokeDasharray="4 4"
                dot={false}
                activeDot={{ r: 5 }}
              />
            )}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}

export function DrawdownChart({ data }: { data: Array<{ date: string; drawdown: number }> }) {
  if (!data.length) return null
  const chartData = data.map((pt) => ({ date: pt.date, drawdownPct: Number((pt.drawdown * 100).toFixed(2)) }))

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h3 className="shrink-0 text-sm font-semibold text-foreground">回撤(%)</h3>
        <span className="min-w-0 flex-1 text-xs text-muted-foreground">从前高到谷底的跌幅</span>
      </div>
      <div className="h-44 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={chartData} margin={{ top: 6, right: 12, left: 4, bottom: 4 }}>
            <CartesianGrid vertical={false} strokeDasharray="3 3" stroke="hsl(var(--border))" />
            <XAxis dataKey="date" tick={{ fontSize: 11 }} minTickGap={36} stroke="hsl(var(--muted-foreground))" />
            <YAxis
              tick={{ fontSize: 11 }}
              stroke="hsl(var(--muted-foreground))"
              tickFormatter={(v: number) => `${v}%`}
              width={56}
            />
            <Tooltip
              contentStyle={TOOLTIP_STYLE}
              formatter={(value: number) => [`${value.toFixed(2)}%`, '回撤']}
            />
            <Area
              type="monotone"
              dataKey="drawdownPct"
              name="回撤"
              stroke="#ec4647"
              fill="#ec4647"
              fillOpacity={0.16}
              strokeWidth={1.75}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}

export function SleeveWeightsChart({
  history,
  sleeveNames,
  labels,
}: {
  history: Array<Record<string, string | number>>
  sleeveNames: string[]
  /** What each line is called in the legend, beside `sleeveNames`; a key when left out. */
  labels?: string[]
}) {
  if (!history.length || !sleeveNames.length) return null
  const cappedSleeves = sleeveNames.slice(0, QUANT_SERIES_COLORS.length)

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h3 className="shrink-0 text-sm font-semibold text-foreground">各策略的资金占比</h3>
        <span className="min-w-0 flex-1 text-xs text-muted-foreground">每次调仓时各策略分到的资金份额</span>
      </div>
      <div className="h-52 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={history} margin={{ top: 6, right: 12, left: 4, bottom: 4 }}>
            <CartesianGrid vertical={false} strokeDasharray="3 3" stroke="hsl(var(--border))" />
            <XAxis dataKey="date" tick={{ fontSize: 11 }} minTickGap={36} stroke="hsl(var(--muted-foreground))" />
            <YAxis
              domain={[0, 1]}
              ticks={[0, 0.25, 0.5, 0.75, 1]}
              tick={{ fontSize: 11 }}
              stroke="hsl(var(--muted-foreground))"
              tickFormatter={(v: number) => `${Math.round(v * 100)}%`}
              width={56}
            />
            <Tooltip
              contentStyle={TOOLTIP_STYLE}
              formatter={(value: number, name: string) => [`${(value * 100).toFixed(1)}%`, name]}
            />
            <Legend
              wrapperStyle={{ fontSize: '12px' }}
              payload={cappedSleeves.map((name, idx) => ({
                value: labels?.[idx] ?? name,
                type: 'square',
                color: QUANT_SERIES_COLORS[idx],
              }))}
              formatter={(value: string) => <span className="text-foreground">{value}</span>}
            />
            {cappedSleeves.map((name, idx) => (
              <Area
                key={name}
                type="stepAfter"
                dataKey={name}
                stackId="sleeves"
                stroke="#ffffff"
                strokeWidth={1.5}
                fill={QUANT_SERIES_COLORS[idx]}
                fillOpacity={0.82}
              />
            ))}
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}

function corrCellBg(val: number | null): string {
  if (val === null || !Number.isFinite(val)) return 'transparent'
  const clamped = Math.max(-1, Math.min(1, val))
  const alpha = Math.abs(clamped) * 0.28
  if (clamped >= 0) return `rgba(236, 70, 71, ${alpha.toFixed(3)})`
  return `rgba(37, 125, 224, ${alpha.toFixed(3)})`
}

export function CorrelationMatrixTable({
  matrix,
  title,
  nameOf = keyAsName,
  cornerLabel = 'Series',
}: {
  matrix: Record<string, Record<string, number | null>>
  title: string
  /** Reads a row or column key as its name; a surface without a catalog states the key. */
  nameOf?: SleeveNamer
  cornerLabel?: string
}) {
  const keys = Object.keys(matrix)
  if (!keys.length) return null

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h3 className="shrink-0 text-sm font-semibold text-foreground">{title}</h3>
        <span className="min-w-0 flex-1 text-xs text-muted-foreground">Diverging cool (-1) / neutral (0) / warm (+1)</span>
      </div>
      <ScrollRegion className="overflow-x-auto rounded-lg border border-border">
        <table className="w-full text-xs">
          <thead className="bg-muted/50">
            <tr>
              <th scope="col" className="px-3 py-2 text-left font-medium text-muted-foreground">{cornerLabel}</th>
              {keys.map((col) => (
                <th scope="col" key={col} className="px-2.5 py-2 text-right font-medium text-muted-foreground">
                  {nameOf(col)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {keys.map((row) => (
              <tr key={row} className="border-t border-border">
                <td className="px-3 py-2 font-medium text-foreground whitespace-nowrap">{nameOf(row)}</td>
                {keys.map((col) => {
                  const val = matrix[row]?.[col] ?? null
                  return (
                    <td
                      key={col}
                      className="px-2.5 py-2 text-right text-foreground font-mono"
                      style={{ backgroundColor: corrCellBg(val) }}
                    >
                      {val === null ? '—' : val.toFixed(2)}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollRegion>
    </div>
  )
}
