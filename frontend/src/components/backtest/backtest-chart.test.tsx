// @vitest-environment jsdom
import { cleanup, render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

const lines: Array<{ dataKey: string; name?: string; dash?: string }> = vi.hoisted(() => [])
const axis: { format?: (value: string) => string } = vi.hoisted(() => ({}))

// Recharts draws into an SVG that jsdom gives no size; the chart is read by
// the series it hands to Line.
vi.mock('recharts', () => {
  const pass = (props: Record<string, unknown>) => <>{props.children}</>
  return {
    ResponsiveContainer: pass,
    LineChart: pass,
    XAxis: (props: { tickFormatter?: (value: string) => string }) => {
      axis.format = props.tickFormatter
      return null
    },
    YAxis: () => null,
    CartesianGrid: () => null,
    Tooltip: () => null,
    ReferenceLine: () => null,
    Legend: () => <span>legend</span>,
    Line: (props: { dataKey: string; name?: string; strokeDasharray?: string }) => {
      lines.push({ dataKey: props.dataKey, name: props.name, dash: props.strokeDasharray })
      return null
    },
  }
})

import { BacktestChart } from './BacktestChart'

afterEach(() => {
  cleanup()
  lines.length = 0
})

const equity = [
  { date: '2024-01-02', value: 10000 },
  { date: '2024-01-03', value: 10100 },
]

describe('BacktestChart benchmark overlay', () => {
  it('draws a second, dashed line for the benchmark and names the series', () => {
    const { container } = render(
      <BacktestChart
        data={equity}
        initialCash={10000}
        benchmarkSymbol="^GSPC"
        benchmark={[
          { date: '2024-01-02', value: 10000 },
          { date: '2024-01-03', value: 10500 },
        ]}
      />,
    )
    expect(lines).toEqual([
      { dataKey: 'value', name: 'Portfolio', dash: undefined },
      { dataKey: 'benchmark', name: 'Benchmark (^GSPC)', dash: '4 4' },
    ])
    expect(container.textContent).toContain('legend')
  })

  it('labels its date axis by the day, without the time or the zone', () => {
    // The single-symbol route states each bar as a zoned timestamp.
    render(
      <BacktestChart
        data={[{ date: '2022-03-04 00:00:00-05:00', value: 10000 }]}
        initialCash={10000}
      />,
    )
    expect(axis.format?.('2022-03-04 00:00:00-05:00')).toBe('2022-03-04')
    expect(axis.format?.('2024-01-02')).toBe('2024-01-02')
    expect(axis.format?.('2024-01-02T00:00:00Z')).toBe('2024-01-02')
  })

  it('draws the equity alone when no benchmark was named', () => {
    const { container } = render(<BacktestChart data={equity} initialCash={10000} />)
    expect(lines).toEqual([{ dataKey: 'value', name: 'Portfolio', dash: undefined }])
    expect(container.textContent).not.toContain('legend')
  })

  it('draws the equity alone when the benchmark had no data', () => {
    render(
      <BacktestChart
        data={equity}
        initialCash={10000}
        benchmarkSymbol="^GSPC"
        benchmark={null}
      />,
    )
    expect(lines).toEqual([{ dataKey: 'value', name: 'Portfolio', dash: undefined }])
  })
})
