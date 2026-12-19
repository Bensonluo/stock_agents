// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { DistributionSection } from './DistributionSection'

afterEach(cleanup)

describe('DistributionSection', () => {
  it('renders nothing when the result stated no reading', () => {
    const { container } = render(<DistributionSection distribution={null} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('states the daily CVaR and the tail ratio', () => {
    render(
      <DistributionSection
        distribution={{ cvar_95_daily: -0.012, tail_ratio: 1.4, var_95_daily: -0.006 }}
      />,
    )
    const text = screen.getByRole('region', { name: 'Distribution' }).textContent
    expect(text).toContain('Daily VaR 95%-0.60%')
    expect(text).toContain('Daily CVaR 95%-1.20%')
    expect(text).toContain('Tail Ratio 95/51.40x')
  })

  it('reads a missing reading as a dash', () => {
    render(<DistributionSection distribution={{ cvar_95_daily: -0.012, tail_ratio: null }} />)
    const text = screen.getByRole('region', { name: 'Distribution' }).textContent
    expect(text).toContain('Tail Ratio 95/5—')
  })
})
