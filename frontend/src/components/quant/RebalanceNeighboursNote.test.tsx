// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { RebalanceNeighboursNote } from './RebalanceNeighboursNote'

const RESULT = {
  rebalance_neighbours: {
    run: 'weekly',
    rows: [
      { rebalance_freq: 'weekly', sharpe: 1.1042, total_return: 0.118 },
      { rebalance_freq: 'monthly', sharpe: 1.216, total_return: 0.1273 },
    ],
  },
}

describe('RebalanceNeighboursNote', () => {
  it('shows nothing when the result states no reading', () => {
    render(<RebalanceNeighboursNote result={{ metrics: {} }} />)
    expect(screen.queryByRole('note')).toBeNull()
  })

  it('shows each frequency and where the run sits', () => {
    render(<RebalanceNeighboursNote result={RESULT} />)
    const note = screen.getByRole('note', { name: 'Rebalance neighbours' })
    expect(note).toHaveTextContent('this run at Weekly')
    expect(note).toHaveTextContent('Weekly (this run)')
    expect(note).toHaveTextContent('1.10')
    expect(note).toHaveTextContent('12.7%')
    expect(note).toHaveTextContent('Monthly')
    expect(note).toHaveTextContent("This run's 1.10 is the low end of it.")
  })
})
