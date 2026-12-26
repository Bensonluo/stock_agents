'use client'

import { Card, CardContent } from '@/components/ui/card'
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  ReferenceLine,
  Legend,
} from 'recharts'
import { mergeBenchmarkCurve } from '@/lib/backtest-benchmark-curve'
import { axisDay, moneySymbol } from '@/lib/format'

interface BacktestChartProps {
  data: Array<{ date: string; value: number }>
  initialCash: number
  /** The benchmark the request named; its path is drawn beside the equity when it has one. */
  benchmarkSymbol?: string | null
  benchmark?: Array<{ date: string; value: number }> | null
  /** The stock the run is about: its own price unit signs every amount. */
  symbol?: string
}

export function BacktestChart({
  data,
  initialCash,
  benchmarkSymbol = null,
  benchmark = null,
  symbol = 'AAPL',
}: BacktestChartProps) {
  const money = moneySymbol(symbol)
  const rows = mergeBenchmarkCurve(data, benchmark)
  const hasBenchmark = rows.some((d) => typeof d.benchmark === 'number')
  const benchmarkName = `基准 (${benchmarkSymbol})`
  const values = [...rows.map((d) => d.value), ...rows.map((d) => d.benchmark ?? d.value)]
  const maxValue = Math.max(...values)
  const minValue = Math.min(...values)

  return (
    <Card>
      <CardContent className="p-6">
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={rows} margin={{ top: 5, right: 5, left: 0, bottom: 5 }}>
              <CartesianGrid strokeDasharray="3 3" className="stroke-muted" />
              <XAxis
                dataKey="date"
                className="text-xs"
                minTickGap={32}
                tickFormatter={axisDay}
              />
              <YAxis
                domain={[minValue * 0.95, maxValue * 1.05]}
                tickFormatter={(value) => `${money}${(value / 1000).toFixed(0)}k`}
                className="text-xs"
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: 'hsl(var(--card))',
                  border: '1px solid hsl(var(--border))',
                  borderRadius: '0.5rem',
                }}
                labelFormatter={(label) => String(label)}
                formatter={(value: number, name: string) => [`${money}${value.toFixed(2)}`, name]}
              />
              {hasBenchmark && (
                <Legend
                  wrapperStyle={{ fontSize: '12px' }}
                  formatter={(value: string) => <span className="text-foreground">{value}</span>}
                />
              )}
              <ReferenceLine
                y={initialCash}
                stroke="hsl(var(--muted-foreground))"
                strokeDasharray="3 3"
                label={{ value: '初始资金', fill: 'hsl(var(--muted-foreground))', fontSize: 12 }}
              />
              <Line
                type="monotone"
                dataKey="value"
                name="策略"
                stroke="hsl(var(--primary))"
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 6 }}
              />
              {hasBenchmark && (
                <Line
                  type="monotone"
                  dataKey="benchmark"
                  name={benchmarkName}
                  stroke="hsl(var(--muted-foreground))"
                  strokeDasharray="4 4"
                  strokeWidth={2}
                  dot={false}
                  activeDot={{ r: 5 }}
                  connectNulls
                />
              )}
            </LineChart>
          </ResponsiveContainer>
        </div>
      </CardContent>
    </Card>
  )
}
