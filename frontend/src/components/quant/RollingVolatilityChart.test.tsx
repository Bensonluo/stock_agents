// @vitest-environment jsdom
import { cleanup, render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

const drawn: Array<{ dataKey: string; lines: unknown[]; reference: unknown; name?: string }> = vi.hoisted(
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
    XAxis: () => null,
    YAxis: () => null,
    CartesianGrid: () => null,
    Tooltip: () => null,
    Legend: pass,
    ReferenceLine: (props: { y: unknown }) => {
      drawn.push({ dataKey: 'reference', lines: [], reference: props.y })
      return null
    },
    Line: (props: { name?: string; dataKey: string }) => {
      drawn.push({ dataKey: `line:${props.dataKey}`, lines: [], reference: null, name: props.name })
      return null
    },
  }
})

import { RollingVolatilityChart } from './RollingVolatilityChart'

const points = [
  { date: '2024-01-01', equity: 100, benchmark: 200 },
  { date: '2024-01-02', equity: 101, benchmark: 202 },
  { date: '2024-01-03', equity: 103.02, benchmark: 202 },
  { date: '2024-01-04', equity: 106.1106, benchmark: 202 },
]

afterEach(() => {
  cleanup()
  drawn.length = 0
})

describe('RollingVolatilityChart', () => {
  it('draws one point per whole window with the mean as its reference', () => {
    const { container } = render(<RollingVolatilityChart points={points} window={2} />)
    const chart = drawn.find((entry) => entry.dataKey === 'chart')
    const reference = drawn.find((entry) => entry.dataKey === 'reference')
    expect(chart?.lines).toHaveLength(2)
    expect(reference?.reference).toBeCloseTo(0.0070711 * Math.sqrt(252), 5)
    expect(container.textContent).toContain('Rolling Volatility (2 bars)')
    expect(drawn.some((entry) => entry.dataKey === 'line:vol')).toBe(true)
    // The benchmark here never moves, so its volatility reads zero and is drawn flat.
    expect(drawn.some((entry) => entry.dataKey === 'line:benchmarkVol')).toBe(true)
  })

  it('draws the run alone when the curve carries no benchmark', () => {
    render(<RollingVolatilityChart points={points.map(({ date, equity }) => ({ date, equity }))} window={2} />)
    expect(drawn.some((entry) => entry.dataKey === 'line:vol')).toBe(true)
    expect(drawn.some((entry) => entry.dataKey === 'line:benchmarkVol')).toBe(false)
  })

  it('states that the run is too short instead of drawing an empty chart', () => {
    const { container } = render(<RollingVolatilityChart points={points.slice(0, 2)} window={126} />)
    expect(drawn).toHaveLength(0)
    expect(container.textContent).toContain('曲线不足 126 根 bar,不画滚动波动率')
  })
})
