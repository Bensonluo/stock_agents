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
    expect(text).toContain('Path Max Drawdown12.00%')
    expect(text).toContain('Path Max Drawdown (95th)20.00%')
    expect(text).toContain("Paths Drawing This Run's37.00%")
    expect(text).toContain('Path Ending Return (5th)-5.00%')
    expect(text).toContain('Path Ending Return (95th)+42.00%')
  })

  it('reads a missing reading as a dash', () => {
    render(<MonteCarloSection reading={{ ...stated, max_drawdown_p95: null }} />)
    const text = screen.getByRole('region', { name: /打乱顺序模拟/ }).textContent
    expect(text).toContain('Path Max Drawdown (95th)—')
    expect(text).toContain('Path Ending Return (95th)+42.00%')
    expect(text).toContain('Path Max Drawdown12.00%')
  })
})
