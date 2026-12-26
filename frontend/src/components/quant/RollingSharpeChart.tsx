'use client'

import { chartTitleWithWindow } from '@/lib/chart-title'
import { axisDay } from '@/lib/format'

import {
  CartesianGrid,
  Line,
  Legend,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { buildRollingSharpe, ROLLING_SHARPE_WINDOW } from '@/lib/rolling-sharpe'
import { QUANT_SERIES_COLORS, TOOLTIP_STYLE } from './QuantCharts'

export function RollingSharpeChart({
  points,
  window = ROLLING_SHARPE_WINDOW,
  title = 'Rolling Sharpe',
  subject = '滚动夏普比率',
}: {
  points: ReadonlyArray<{ date: string; equity: number; benchmark?: number | null }>
  window?: number
  /** The chart's heading, before the window. */
  title?: string
  /** What the short-curve note says is not drawn, for a curve that is not the run's own. */
  subject?: string
}) {
  const rolling = buildRollingSharpe(points, window)
  if (!rolling.length) {
    return (
      <p className="text-xs text-muted-foreground">
        曲线不足 {window} 根 bar，不画{subject}
      </p>
    )
  }
  const mean = rolling.reduce((sum, point) => sum + point.sharpe, 0) / rolling.length
  const hasBenchmark = rolling.some((point) => point.benchmarkSharpe !== undefined)

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h3 className="shrink-0 text-sm font-semibold text-foreground">
          {chartTitleWithWindow(title, window)}
        </h3>
        <span className="min-w-0 flex-1 text-xs text-muted-foreground">
          年化，虚线为窗口读数的均值 {mean.toFixed(2)}
        </span>
      </div>
      <div className="h-44 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={rolling} margin={{ top: 6, right: 12, left: 4, bottom: 4 }}>
            <CartesianGrid vertical={false} strokeDasharray="3 3" stroke="hsl(var(--border))" />
            <XAxis
              dataKey="date"
              tick={{ fontSize: 11 }}
              minTickGap={36}
              stroke="hsl(var(--muted-foreground))"
              tickFormatter={axisDay}
            />
            <YAxis domain={['auto', 'auto']} tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" width={56} />
            <Tooltip
              contentStyle={TOOLTIP_STYLE}
              formatter={(value: number) => [value.toFixed(2), '滚动夏普比率']}
            />
            <ReferenceLine y={mean} stroke="hsl(var(--muted-foreground))" strokeDasharray="4 4" />
            <ReferenceLine y={0} stroke="hsl(var(--foreground))" strokeWidth={1.5} />
            {hasBenchmark && <Legend wrapperStyle={{ fontSize: 11 }} iconType="plainline" />}
            {hasBenchmark && (
              <Line
                type="monotone"
                dataKey="benchmarkSharpe"
                name="基准夏普比率"
                stroke="hsl(var(--muted-foreground))"
                strokeWidth={1.25}
                strokeDasharray="4 3"
                dot={false}
                connectNulls
                activeDot={{ r: 3 }}
              />
            )}
            <Line
              type="monotone"
              dataKey="sharpe"
              name="滚动夏普比率"
              stroke={QUANT_SERIES_COLORS[2]}
              strokeWidth={1.75}
              dot={false}
              activeDot={{ r: 4 }}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
