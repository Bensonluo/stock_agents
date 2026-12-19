// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { SleeveSignalNote } from './SleeveSignalNote'

const SLEEVE = {
  avg_weight: 0,
  annualized_return: 0,
  annualized_volatility: 0,
  sharpe: null,
  cumulative_return_contribution: 0,
  rebalances_without_signal: 11,
  first_signal_date: '2024-12-31',
  inactive_reasons: { insufficient_history: 11 },
}

describe('SleeveSignalNote', () => {
  it('states which sleeves named no target', () => {
    render(<SleeveSignalNote sleeves={{ dual_momentum: SLEEVE }} />)
    const note = screen.getByRole('note', { name: 'Sleeves without a target' })
    expect(note.textContent).toContain('Sleeves Without a Target · 1 sleeve')
    expect(note.textContent).toContain('dual_momentum named no target at 11 rebalances')
  })

  it('shows nothing when every sleeve named a target', () => {
    const { container } = render(<SleeveSignalNote sleeves={{ a: { avg_weight: 1 } }} />)
    expect(container).toBeEmptyDOMElement()
  })
})
