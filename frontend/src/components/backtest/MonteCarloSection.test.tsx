// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { MonteCarloSection } from './MonteCarloSection'

afterEach(cleanup)

const stated = {
  sims: 1000,
  max_drawdown_median: 0.12,
  max_drawdown_p95: 0.2,
  max_drawdown_worst: 0.31,
  terminal_return_p5: -0.05,
  terminal_return_p95: 0.42,
  run_max_drawdown_share: 0.37,
}

describe('MonteCarloSection', () => {
  it('renders nothing when the run stated no reading', () => {
    const { container } = render(<MonteCarloSection reading={null} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('states the drawdowns and the endings of the shuffled paths', () => {
    render(<MonteCarloSection reading={stated} />)
    const text = screen.getByRole('region', { name: /打乱顺序模拟/ }).textContent
    expect(text).toContain('1000 条路径')
    expect(text).toContain('路径最大回撤(中位数)12.00%')
    expect(text).toContain('路径最大回撤(95 分位)20.00%')
    expect(text).toContain("回撤不小于本次的路径占比37.00%")
    expect(text).toContain('路径期末收益(5 分位)-5.00%')
    expect(text).toContain('路径期末收益(95 分位)+42.00%')
  })

  it('reads a missing reading as a dash', () => {
    render(<MonteCarloSection reading={{ ...stated, max_drawdown_p95: null }} />)
    const text = screen.getByRole('region', { name: /打乱顺序模拟/ }).textContent
    expect(text).toContain('路径最大回撤(95 分位)—')
    expect(text).toContain('路径期末收益(95 分位)+42.00%')
    expect(text).toContain('路径最大回撤(中位数)12.00%')
  })
})
