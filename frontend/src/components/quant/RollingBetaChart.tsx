'use client'

import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { axisDay } from '@/lib/format'
import { buildRollingBeta, ROLLING_BETA_WINDOWS } from '@/lib/rolling-beta'
import { QUANT_SERIES_COLORS, TOOLTIP_STYLE } from './QuantCharts'

const MONTHS = ['6 个月', '12 个月'] as const

const WINDOWS = ROLLING_BETA_WINDOWS.map((window, index) => ({ window, name: MONTHS[index] }))

export function RollingBetaChart({
  points,
  windows = WINDOWS,
  title = '组合的滚动 beta',
  subject = '滚动 beta',
}: {
  points: ReadonlyArray<{ date: string; equity: number; benchmark?: number }>
  /** The windows to draw, shortest first; the two defaults name pyfolio's 6- and 12-month windows in Chinese. */
  windows?: ReadonlyArray<{ window: number; name: string }>
  title?: string
  /** What the note names when the shared bars are too few. */
  subject?: string
}) {
  const hasBenchmark = points.some((point) => typeof point.benchmark === 'number')
  if (!hasBenchmark) return null

  const readings = windows.map((entry) => ({ ...entry, data: buildRollingBeta(points, entry.window) }))
  if (readings.every((entry) => entry.data.length === 0)) {
    return (
      <p className="text-xs text-muted-foreground">
        与基准共享的 bar 不足 {windows[0].window} 根，不画{subject}
      </p>
    )
  }

  // One row per date a window states, so the axis reads each date once, in order.
  const rows: Array<Record<string, string | number | undefined>> = []
  const seen = new Map<string, Record<string, string | number | undefined>>()
  for (const entry of readings) {
    for (const point of entry.data) {
      const row = seen.get(point.date) ?? { date: point.date }
      row[entry.name] = point.beta
      if (!seen.has(point.date)) {
        seen.set(point.date, row)
        rows.push(row)
      }
    }
  }
  rows.sort((a, b) => String(a.date).localeCompare(String(b.date)))

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h3 className="shrink-0 text-sm font-semibold text-foreground">{title}</h3>
        <span className="min-w-0 flex-1 text-xs text-muted-foreground">各窗口内策略收益对基准收益的 beta，虚线为 1</span>
      </div>
      <div className="h-44 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={rows} margin={{ top: 6, right: 12, left: 4, bottom: 4 }}>
            <CartesianGrid vertical={false} strokeDasharray="3 3" stroke="hsl(var(--border))" />
            <XAxis
              dataKey="date"
              tick={{ fontSize: 11 }}
              minTickGap={36}
              stroke="hsl(var(--muted-foreground))"
              tickFormatter={axisDay}
            />
            <YAxis domain={['auto', 'auto']} tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" width={48} />
            <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(value: number, name: string) => [value.toFixed(2), name]} />
            <ReferenceLine y={1} stroke="hsl(var(--muted-foreground))" strokeDasharray="4 4" />
            <Legend
              wrapperStyle={{ fontSize: '12px' }}
              formatter={(value: string) => <span className="text-foreground">{value}</span>}
            />
            {readings.map((entry, index) => (
              <Line
                key={entry.name}
                type="monotone"
                dataKey={entry.name}
                name={entry.name}
                stroke={QUANT_SERIES_COLORS[index % QUANT_SERIES_COLORS.length]}
                strokeWidth={1.75}
                dot={false}
                activeDot={{ r: 4 }}
                connectNulls
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
