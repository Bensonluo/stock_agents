// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

const drawn: Array<{ kind: string; value: unknown }> = vi.hoisted(() => [])

// Recharts draws into an SVG that jsdom gives no size; the chart is read by
// the headings it states and the names it hands to its lines.
vi.mock('recharts', () => {
  const pass = (props: Record<string, unknown>) => <>{props.children}</>
  const series = (props: { name?: string }) => {
    drawn.push({ kind: 'series', value: props.name })
    return null
  }
  return {
    ResponsiveContainer: pass,
    LineChart: pass,
    AreaChart: pass,
    XAxis: () => null,
    YAxis: () => null,
    CartesianGrid: () => null,
    Tooltip: () => null,
    Legend: (props: { payload?: Array<{ value?: string }> }) => (
      <>{(props.payload ?? []).map((entry) => entry.value)}</>
    ),
    Line: series,
    Area: series,
  }
})

import {
  thousandsTick,
  CorrelationMatrixTable,
  DrawdownChart,
  EquityBenchmarkChart,
  SleeveWeightsChart,
} from './QuantCharts'

const curve = [
  { date: '2024-01-01', equity: 100, benchmark: 100, drawdown: 0 },
  { date: '2024-01-02', equity: 101, benchmark: 100.5, drawdown: 0.01 },
]

afterEach(() => {
  cleanup()
  drawn.length = 0
})

describe('thousandsTick', () => {
  it('keeps the ticks of a narrow range apart, and stays whole over a wide one', () => {
    expect([999250, 999525, 999800, 1000075, 1000350].map(v => thousandsTick(v, 1100)))
      .toEqual(['999.3k', '999.5k', '999.8k', '1000.1k', '1000.4k'])
    expect([0, 250000, 500000, 1000000].map(v => thousandsTick(v, 1000000)))
      .toEqual(['0k', '250k', '500k', '1000k'])
  })
})

describe('QuantCharts', () => {
  it('names the equity chart, its caption and its two lines in Chinese', () => {
    render(<EquityBenchmarkChart data={curve} />)

    expect(screen.getByRole('heading', { name: '组合净值与基准' })).toBeTruthy()
    expect(screen.getByText('单轴净值(基础货币)')).toBeTruthy()
    expect(drawn.filter((entry) => entry.kind === 'series').map((entry) => entry.value)).toEqual([
      '组合',
      '基准',
    ])
  })

  it('keeps the title a surface states', () => {
    render(<EquityBenchmarkChart data={curve} title="拼接的样本外资金曲线" />)

    expect(screen.getByRole('heading', { name: '拼接的样本外资金曲线' })).toBeTruthy()
  })

  it('names the drawdown chart in Chinese', () => {
    render(<DrawdownChart data={curve} />)

    expect(screen.getByRole('heading', { name: '回撤(%)' })).toBeTruthy()
    expect(screen.getByText('从前高到谷底的跌幅')).toBeTruthy()
    expect(drawn.map((entry) => entry.value)).toEqual(['回撤'])
  })

  it('names the sleeve weights chart in Chinese', () => {
    render(<SleeveWeightsChart history={[{ date: '2024-01-01', momentum: 1 }]} sleeveNames={['momentum']} />)

    expect(screen.getByRole('heading', { name: '各策略的资金占比' })).toBeTruthy()
    expect(screen.getByText('每次调仓时各策略分到的资金份额')).toBeTruthy()
  })

  it('labels each sleeve line in its legend with the name it is given', () => {
    render(
      <SleeveWeightsChart
        history={[{ date: '2024-01-01', momentum: 1 }]}
        sleeveNames={['momentum']}
        labels={['动量']}
      />,
    )

    expect(screen.getByText('动量')).toBeTruthy()
    expect(screen.queryByText('momentum')).toBeNull()
  })

  it('reads a correlation table under the names it is given', () => {
    // A matrix without a namer keeps its keys and the `Series` corner.
    const bare = render(<CorrelationMatrixTable matrix={{ a: { a: 1 } }} title="t" />)
    expect(screen.getByRole('columnheader', { name: 'a' })).toBeTruthy()
    expect(screen.getByRole('columnheader', { name: 'Series' })).toBeTruthy()
    bare.unmount()

    render(
      <CorrelationMatrixTable
        matrix={{ a: { a: 1, b: 0.2 }, b: { a: 0.2, b: 1 } }}
        title="各策略收益的相关性"
        nameOf={(key) => `${key} 策略`}
        cornerLabel="策略"
      />,
    )

    expect(screen.getByRole('columnheader', { name: 'b 策略' })).toBeTruthy()
    expect(screen.getByRole('cell', { name: 'a 策略' })).toBeTruthy()
    expect(screen.getByRole('columnheader', { name: '策略' })).toBeTruthy()
  })
})
