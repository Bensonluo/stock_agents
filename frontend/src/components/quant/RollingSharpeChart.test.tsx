// @vitest-environment jsdom
import { cleanup, render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

const drawn: Array<{ dataKey: string; lines: unknown[]; reference: unknown }> = vi.hoisted(() => [])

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
    XAxis: () => null,
    YAxis: () => null,
    CartesianGrid: () => null,
    Tooltip: () => null,
    ReferenceLine: (props: { y: unknown }) => {
      drawn.push({ dataKey: 'reference', lines: [], reference: props.y })
      return null
    },
    Line: () => null,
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
})
