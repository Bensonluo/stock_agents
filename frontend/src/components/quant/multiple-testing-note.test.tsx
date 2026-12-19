// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { MultipleTestingNote } from './MultipleTestingNote'

const RESULT = {
  multiple_testing: {
    alpha: 0.05,
    method: 'bonferroni',
    factors: 2,
    tests: 88,
    pairs: 96,
    unread: 8,
    p_threshold: 0.00056818,
    conventional_t: 2,
    hlz_t: 3,
    cleared: 4,
    rows: Array.from({ length: 88 }, (_, index) => ({
      factor: `f${index}`,
      horizon: 5,
      t_stat_nw: index < 4 ? 4.5 : 1.2,
      p_value: 0.01,
      p_adjusted: 0.88,
      significant: index < 4,
    })),
  },
}

describe('MultipleTestingNote', () => {
  it('states the tests read together and what the count covers', () => {
    render(<MultipleTestingNote result={RESULT} />)

    const note = screen.getByRole('note', { name: 'Multiple testing' })
    expect(note.textContent).toContain('88 IC tests from 2 factors, read together at 5% (Bonferroni)')
    expect(note.textContent).toContain('4 of 88 tests hold at the family-wise rate')
    expect(note.textContent).toContain('8 of 96 factor and horizon pairs read no t-statistic')
    expect(note.textContent).toContain('4 are at or past 2.0')
    expect(note.textContent).toContain('not the factors tried on earlier runs')
  })

  it('shows nothing when the result states no reading', () => {
    render(<MultipleTestingNote result={{ tearsheets: {} }} />)

    expect(screen.queryByRole('note', { name: 'Multiple testing' })).toBeNull()
  })
})
