// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { FactorQuantileTable } from './FactorQuantileTable'

const quantiles = {
  periods: 240,
  mean_returns: { Q1: -0.0212, Q2: 0, Q3: null, Q4: 0.0111, Q5: 0.025 },
  long_short_mean: 0.0462,
  long_short_t_stat: 2.31,
  monotonicity: 1,
}

describe('FactorQuantileTable', () => {
  it('lists the mean forward return of each quantile and the long-short spread with its t-statistic', () => {
    render(<FactorQuantileTable result={{ tearsheets: { mom: { factor_name: 'mom', horizons: { '5': { quantiles } } } } }} />)
    expect(screen.getByRole('table', { name: 'Mean Forward Return by Quantile · horizon 5d' })).toBeTruthy()
    expect(screen.getByRole('row', { name: 'Q1 -2.12%' })).toBeTruthy()
    expect(screen.getByRole('row', { name: 'Q3 —' })).toBeTruthy()
    expect(screen.getByRole('row', { name: 'Q5 - Q1 4.62% (2.31)' })).toBeTruthy()
    expect(screen.getByText(/over 240 periods/)).toBeTruthy()
  })

  it('shows nothing when the result states no quantile reading', () => {
    const { container } = render(<FactorQuantileTable result={{ tearsheets: {} }} />)
    expect(container.textContent).toBe('')
  })
})
