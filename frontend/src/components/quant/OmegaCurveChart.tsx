'use client'

import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import { readOmegaCurve, type OmegaCurveMetrics, type OmegaPoint } from '@/lib/omega-curve'

import { QUANT_SERIES_COLORS, TOOLTIP_STYLE } from './QuantCharts'

function fmtAxis(value: number) {
  return value.toFixed(1)
}

/** One curve beside its benchmark's; a curve of a single point is stated in words. */
export function OmegaCurveChart({
  metrics,
  title = 'Omega Curve',
}: {
  metrics: OmegaCurveMetrics
  title?: string
}) {
  const reading = readOmegaCurve(metrics)
  if (!reading) return null
  const { run, benchmark } = reading
  if (run.length === 1 && !benchmark) {
    return (
      <p className="text-xs text-muted-foreground">
        {title}: Omega {run[0].omega.toFixed(2)}x at a 0% threshold; no bar clears a higher one.
      </p>
    )
  }
  // Each row is one threshold; the two curves may end at different thresholds.
  const thresholds = [...new Set([...run, ...(benchmark ?? [])].map((point) => point.threshold))].sort(
    (a, b) => a - b,
  )
  const pick = (curve: OmegaPoint[] | null, threshold: number) =>
    curve?.find((point) => point.threshold === threshold)?.omega ?? null
  const rows = thresholds.map((threshold) => ({
    threshold: fmtAxis(threshold),
    run: pick(run, threshold),
    benchmark: pick(benchmark, threshold),
  }))
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-foreground">{title}</h3>
        <span className="text-xs text-muted-foreground">
          横轴为年化门槛,纵轴为该门槛下的 Omega;虚线为 1,曲线在它上方表示越过该门槛的收益大于低于它的部分
          {benchmark ? ';橙色虚线为基准' : ''}
        </span>
      </div>
      <div className="h-44 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={rows} margin={{ top: 6, right: 12, left: 4, bottom: 4 }}>
            <CartesianGrid vertical={false} strokeDasharray="3 3" stroke="hsl(var(--border))" />
            <XAxis
              dataKey="threshold"
              tick={{ fontSize: 11 }}
              tickFormatter={(value: string) => `${value}%`}
              stroke="hsl(var(--muted-foreground))"
            />
            <YAxis
              domain={['auto', 'auto']}
              tick={{ fontSize: 11 }}
              tickFormatter={fmtAxis}
              stroke="hsl(var(--muted-foreground))"
              width={48}
            />
            <Tooltip
              contentStyle={TOOLTIP_STYLE}
              formatter={(value: number, name: string) => [`${value.toFixed(2)}x`, name]}
              labelFormatter={(label: string) => `${label}% a year`}
            />
            <ReferenceLine y={1} stroke="hsl(var(--muted-foreground))" strokeDasharray="4 4" />
            <Line
              name="Run"
              type="linear"
              dataKey="run"
              stroke={QUANT_SERIES_COLORS[0]}
              dot={{ r: 2 }}
              strokeWidth={2}
              isAnimationActive={false}
              connectNulls
            />
            {benchmark && (
              <Line
                name="Benchmark"
                type="linear"
                dataKey="benchmark"
                stroke={QUANT_SERIES_COLORS[1]}
                strokeDasharray="5 4"
                dot={false}
                strokeWidth={1.5}
                isAnimationActive={false}
                connectNulls
              />
            )}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
