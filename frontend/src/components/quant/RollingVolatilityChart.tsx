'use client'

import { chartTitleWithWindow } from '@/lib/chart-title'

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
import { buildRollingVolatility, ROLLING_VOLATILITY_WINDOW } from '@/lib/rolling-volatility'
import { QUANT_SERIES_COLORS, TOOLTIP_STYLE } from './QuantCharts'

const percent = (value: number) => `${(value * 100).toFixed(1)}%`

export function RollingVolatilityChart({
  points,
  window = ROLLING_VOLATILITY_WINDOW,
  title = 'Rolling Volatility',
  subject = '滚动波动率',
}: {
  points: ReadonlyArray<{ date: string; equity: number; benchmark?: number | null }>
  window?: number
  /** The chart's heading, before the window. */
  title?: string
  /** What the short-curve note says is not drawn, for a curve that is not the run's own. */
  subject?: string
}) {
  const rolling = buildRollingVolatility(points, window)
  if (!rolling.length) {
    return (
      <p className="text-xs text-muted-foreground">
        曲线不足 {window} 根 bar，不画{subject}
      </p>
    )
  }
  const mean = rolling.reduce((sum, point) => sum + point.vol, 0) / rolling.length
  const hasBenchmark = rolling.some((point) => point.benchmarkVol !== undefined)

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h3 className="shrink-0 text-sm font-semibold text-foreground">
          {chartTitleWithWindow(title, window)}
        </h3>
        <span className="min-w-0 flex-1 text-xs text-muted-foreground">
          年化，虚线为窗口读数的均值 {percent(mean)}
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
            <YAxis
              domain={[0, 'auto']}
              tick={{ fontSize: 11 }}
              stroke="hsl(var(--muted-foreground))"
              width={52}
              tickFormatter={percent}
            />
            <Tooltip
              contentStyle={TOOLTIP_STYLE}
              formatter={(value: number, name: string) => [percent(value), name]}
              labelFormatter={axisDay}
            />
            <ReferenceLine y={mean} stroke="hsl(var(--muted-foreground))" strokeDasharray="4 4" />
            {hasBenchmark && <Legend wrapperStyle={{ fontSize: 11 }} iconType="plainline" />}
            {hasBenchmark && (
              <Line
                type="monotone"
                dataKey="benchmarkVol"
                name="基准波动率"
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
              dataKey="vol"
              name="波动率"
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
