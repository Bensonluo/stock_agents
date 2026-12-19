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
    const note = screen.getByRole('note', { name: '没出目标的策略' })
    expect(note.textContent).toContain('没出目标的策略 · 1 个')
    expect(note.textContent).toContain('dual_momentum 有 11 次调仓没有给出目标')
  })

  it('reads a sleeve as the Chinese name its catalog states', () => {
    const nameOf = (key: string) => (key === 'dual_momentum' ? '双动量' : key)
    render(<SleeveSignalNote sleeves={{ dual_momentum: SLEEVE }} nameOf={nameOf} />)
    const note = screen.getByRole('note', { name: '没出目标的策略' })
    expect(note.textContent).toContain('双动量 有 11 次调仓没有给出目标')
    expect(note.textContent).not.toContain('dual_momentum')
  })

  it('shows nothing when every sleeve named a target', () => {
    const { container } = render(<SleeveSignalNote sleeves={{ a: { avg_weight: 1 } }} />)
    expect(container).toBeEmptyDOMElement()
  })
})
