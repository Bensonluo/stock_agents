// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { BenchmarkSection } from './BenchmarkSection'

afterEach(cleanup)

describe('BenchmarkSection', () => {
  it('renders nothing when the request named no benchmark', () => {
    const { container } = render(<BenchmarkSection benchmark={null} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('states the benchmark return and the run against it', () => {
    render(
      <BenchmarkSection
        benchmark={{
          symbol: '^GSPC',
          unavailable: false,
          total_return: 0.2,
          excess: -0.05,
          beta: 1.1,
          alpha_annualized: -0.02,
          upside_capture: 0.9,
          downside_capture: 1.2,
          tracking_error: 0.14,
          information_ratio: -0.3,
          capture_ratio: 0.75,
          batting_average: 0.46,
          benchmark_correlation: 0.8,
          benchmark_r_squared: 0.64,
          benchmark_max_drawdown: 0.15,
          drawdown_reduction: -0.02,
        }}
      />,
    )
    const text = screen.getByRole('region', { name: 'vs ^GSPC' }).textContent
    expect(text).toContain('vs ^GSPC')
    expect(text).toContain('Benchmark Return+20.00%')
    expect(text).toContain('Excess-5.00%')
    expect(text).toContain('Beta1.10')
    expect(text).toContain('Upside Capture0.90x')
    expect(text).toContain('Downside Capture1.20x')
    expect(text).toContain('Tracking Error14.00%')
    expect(text).toContain('Information Ratio-0.30')
    expect(text).toContain('Capture Ratio0.75x')
    expect(text).toContain('Batting Average46.0%')
    expect(text).toContain('Correlation0.80')
    expect(text).toContain('R²0.64')
    expect(text).not.toContain('Benchmark Max Drawdown')
    // The fall against the benchmark is a group of its own, named after the benchmark.
    const fall = screen.getByRole('region', { name: '^GSPC Fall' }).textContent
    expect(fall).toContain('Benchmark Max Drawdown15.00%')
    expect(fall).toContain('Drawdown Reduction-2.00%')
  })

  it('says so when the benchmark data did not arrive', () => {
    render(<BenchmarkSection benchmark={{ symbol: '^GSPC', unavailable: true }} />)
    expect(screen.getByText(/基准 \^GSPC 没有取到行情/)).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'vs ^GSPC' })).toBeNull()
  })
})
