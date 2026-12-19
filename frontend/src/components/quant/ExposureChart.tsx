'use client'

import { Area, AreaChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { axisDay } from '@/lib/format'
import { buildExposure } from '@/lib/exposure'
import { QUANT_SERIES_COLORS, TOOLTIP_STYLE } from './QuantCharts'

const percent = (value: number) => `${(value * 100).toFixed(1)}%`

/**
 * The share of the book's equity held in positions at each close, the rest
 * being cash. A curve that states no cash says so instead of drawing.
 */
export function ExposureChart({
  points,
  firstTargetDate,
  title = 'Invested Share',
}: {
  points: ReadonlyArray<{ date: string; equity: number; cash?: number | null }>
  /** The date the run's schedule first held a target, when it states one. */
  firstTargetDate?: string | null
  /** The chart's heading. */
  title?: string
}) {
  const reading = buildExposure(points, firstTargetDate)
  if (!reading) {
    return <p className="text-xs text-muted-foreground">这条曲线没有陈述每根 bar 的现金,不画仓位占比</p>
  }
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-foreground">{title}</h3>
        <span className="text-xs text-muted-foreground">
          每根 bar 收盘时持仓占权益的比例,其余为现金 · 平均 {percent(reading.mean)},最低{' '}
          {percent(reading.lowest.invested)}
          ({reading.lowest.date})
          {reading.sinceFirstTarget && (
            <>
              ;首个目标 {reading.sinceFirstTarget.date} 之前的 {reading.sinceFirstTarget.barsBefore} 根 bar 全是现金,
              之后平均 {percent(reading.sinceFirstTarget.meanAfter)}
            </>
          )}
        </span>
      </div>
      <div className="h-44 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={reading.points} margin={{ top: 6, right: 12, left: 4, bottom: 4 }}>
            <CartesianGrid vertical={false} strokeDasharray="3 3" stroke="hsl(var(--border))" />
            <XAxis
              dataKey="date"
              tick={{ fontSize: 11 }}
              minTickGap={36}
              stroke="hsl(var(--muted-foreground))"
              tickFormatter={axisDay}
            />
            <YAxis
              domain={[0, 1]}
              tick={{ fontSize: 11 }}
              stroke="hsl(var(--muted-foreground))"
              width={52}
              tickFormatter={percent}
            />
            <Tooltip
              contentStyle={TOOLTIP_STYLE}
              formatter={(value: number) => [percent(value), 'Invested']}
              labelFormatter={axisDay}
            />
            <ReferenceLine
              y={reading.mean}
              stroke="hsl(var(--muted-foreground))"
              strokeDasharray="4 4"
            />
            {reading.sinceFirstTarget && (
              <ReferenceLine
                x={reading.sinceFirstTarget.date}
                stroke="hsl(var(--muted-foreground))"
                strokeDasharray="3 3"
              />
            )}
            <Area
              type="stepAfter"
              dataKey="invested"
              stroke={QUANT_SERIES_COLORS[2]}
              strokeWidth={1.5}
              fill={QUANT_SERIES_COLORS[2]}
              fillOpacity={0.15}
              dot={false}
              activeDot={{ r: 3 }}
              isAnimationActive={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
