// @vitest-environment jsdom
import { cleanup, render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

const drawn: Array<{ dataKey: string; lines: unknown[]; reference: unknown }> = vi.hoisted(
  () => [],
)

// Recharts draws into an SVG that jsdom gives no size; the chart is read by
// the data it hands to Line and ReferenceLine.
vi.mock('recharts', () => {
  const pass = (props: Record<string, unknown>) => <>{props.children}</>
  return {
    ResponsiveContainer: pass,
    LineChart: (props: { data: unknown; children?: React.ReactNode }) => {
      drawn.push({ dataKey: 'chart', lines: props.data as unknown[], reference: null })
      return <>{props.children}</>
    },
    XAxis: (props: { tickFormatter?: (value: string) => string }) => (
      <span data-axis={props.tickFormatter?.('2023-07-31 00:00:00-04:00')} />
    ),
    YAxis: () => null,
    CartesianGrid: () => null,
    Tooltip: () => null,
    Legend: pass,
    ReferenceLine: (props: { y: unknown }) => {
      drawn.push({ dataKey: 'reference', lines: [], reference: props.y })
      return null
    },
    Line: (props: { dataKey: string }) => {
      drawn.push({ dataKey: `line:${props.dataKey}`, lines: [], reference: null })
      return null
    },
  }
})

import type { EquityPoint } from '@/lib/quant-api'
import { RollingSharpeChart } from './RollingSharpeChart'

const point = (date: string, equity: number): EquityPoint => ({
  date,
  equity,
  cash: 0,
  return: 0,
  drawdown: 0,
  turnover: 0,
})

afterEach(() => {
  cleanup()
  drawn.length = 0
})

describe('RollingSharpeChart', () => {
  it('draws one point per whole window with the mean as its reference', () => {
    const { container } = render(
      <RollingSharpeChart
        points={[
          point('2024-01-01', 100),
          point('2024-01-02', 101),
          point('2024-01-03', 103.02),
          point('2024-01-04', 106.1106),
        ]}
        window={2}
      />,
    )
    const chart = drawn.find((entry) => entry.dataKey === 'chart')
    const reference = drawn.find((entry) => entry.dataKey === 'reference')
    expect(chart?.lines).toHaveLength(2)
    // The mean of the two windows: 2.1213 and 3.5355 before annualizing.
    expect(reference?.reference).toBeCloseTo(2.8284 * Math.sqrt(252), 3)
    expect(container.textContent).toContain('Rolling Sharpe (2 bars)')
  })

  it('states that the run is too short instead of drawing an empty chart', () => {
    const { container } = render(
      <RollingSharpeChart points={[point('2024-01-01', 100), point('2024-01-02', 101)]} window={126} />,
    )
    expect(drawn).toHaveLength(0)
    expect(container.textContent).toContain('126')
  })

  it('draws the benchmark Sharpe when a window states one and a line at zero', () => {
    render(
      <RollingSharpeChart
        points={[
          { ...point('2024-01-01', 100), benchmark: 200 },
          { ...point('2024-01-02', 101), benchmark: 204 },
          { ...point('2024-01-03', 103.02), benchmark: 208.08 },
          { ...point('2024-01-04', 106.1106), benchmark: 212.4416 },
        ]}
        window={2}
      />,
    )
    expect(drawn.some((entry) => entry.dataKey === 'line:sharpe')).toBe(true)
    expect(drawn.some((entry) => entry.dataKey === 'line:benchmarkSharpe')).toBe(true)
    // The mean is drawn first, then zero: the zero line tells a negative stretch from a positive one.
    const references = drawn.filter((entry) => entry.dataKey === 'reference').map((entry) => entry.reference)
    // Windows (1 %, 2 %) and (2 %, 3 %): mean of 2.1213 and 3.5355, each times sqrt(252).
    expect(references[0]).toBeCloseTo(44.8999, 3)
    expect(references[1]).toBe(0)
  })

  it('draws no benchmark line when no window states a benchmark Sharpe', () => {
    render(
      <RollingSharpeChart
        points={[
          { ...point('2024-01-01', 100), benchmark: 100 },
          { ...point('2024-01-02', 101), benchmark: 100 },
          { ...point('2024-01-03', 103.02), benchmark: 100 },
          { ...point('2024-01-04', 106.1106), benchmark: 100 },
        ]}
        window={2}
      />,
    )
    expect(drawn.some((entry) => entry.dataKey === 'line:benchmarkSharpe')).toBe(false)
  })

  it('labels a bar the route states with its time by its day alone', () => {
    const { container } = render(<RollingSharpeChart points={Array.from({ length: 130 }, (_, i) => point(`2023-07-31 00:00:00-04:00`, 1 + i * 0.01))} />)
    expect(container.querySelector('[data-axis]')?.getAttribute('data-axis')).toBe('2023-07-31')
  })
})
