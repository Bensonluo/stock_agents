// @vitest-environment jsdom
import { cleanup, render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

const drawn: Array<{ kind: string; value: unknown; data: unknown }> = vi.hoisted(() => [])

// Recharts draws into an SVG that jsdom gives no size; the chart is read by
// the data it hands to Line and ReferenceLine.
vi.mock('recharts', () => {
  const pass = (props: Record<string, unknown>) => <>{props.children}</>
  return {
    ResponsiveContainer: pass,
    LineChart: (props: { data: unknown; children?: React.ReactNode }) => {
      drawn.push({ kind: 'chart', value: null, data: props.data })
      return <>{props.children}</>
    },
    XAxis: (props: { tickFormatter?: (value: string) => string }) => {
      drawn.push({ kind: 'tick', value: props.tickFormatter, data: null })
      return null
    },
    YAxis: () => null,
    CartesianGrid: () => null,
    Tooltip: () => null,
    Legend: () => <span>legend</span>,
    ReferenceLine: (props: { y: unknown }) => {
      drawn.push({ kind: 'reference', value: props.y, data: null })
      return null
    },
    Line: (props: { dataKey: string; name?: string; data: unknown }) => {
      drawn.push({ kind: 'line', value: props.name, data: null })
      return null
    },
  }
})

import { RollingBetaChart } from './RollingBetaChart'

const curve = [
  { date: '2024-01-01', equity: 100, benchmark: 100 },
  { date: '2024-01-02', equity: 101, benchmark: 100.5 },
  { date: '2024-01-03', equity: 103.02, benchmark: 101.505 },
]

afterEach(() => {
  cleanup()
  drawn.length = 0
})

describe('RollingBetaChart', () => {
  it('draws one line per window with a reference at beta one', () => {
    const { container } = render(<RollingBetaChart points={curve} windows={[
        { window: 2, name: '6-mo' },
        { window: 3, name: '12-mo' },
      ]} />)
    const lines = drawn.filter((entry) => entry.kind === 'line')
    expect(lines.map((line) => line.value)).toEqual(['6-mo', '12-mo'])
    // One row per date either window states, so the axis reads the dates once, in order.
    const rows = drawn.find((entry) => entry.kind === 'chart')?.data as Array<Record<string, number>>
    expect(rows.map((row) => row.date)).toEqual(['2024-01-03'])
    expect(rows[0]['6-mo']).toBeCloseTo(2, 9)
    expect(drawn.find((entry) => entry.kind === 'reference')?.value).toBe(1)
    expect(container.textContent).toContain('Rolling Portfolio Beta')
  })

  it('shows a zoned date by its day only', () => {
    render(
      <RollingBetaChart
        points={curve.map((point) => ({ ...point, date: '2024-01-03 00:00:00-05:00' }))}
        windows={[{ window: 2, name: '6-mo' }]}
      />,
    )
    const format = drawn.find((entry) => entry.kind === 'tick')?.value as (value: string) => string
    expect(format('2024-01-03 00:00:00-05:00')).toBe('2024-01-03')
  })

  it('draws nothing when the run has no benchmark', () => {
    const { container } = render(<RollingBetaChart points={curve.map(({ date, equity }) => ({ date, equity }))} />)
    expect(container.textContent).toBe('')
    expect(drawn.filter((entry) => entry.kind !== 'chart')).toHaveLength(0)
  })

  it('says so when the benchmark is too short for either window', () => {
    const { container } = render(<RollingBetaChart points={curve.slice(0, 2)} />)
    expect(container.textContent).toContain('126')
    expect(drawn).toHaveLength(0)
  })
})
