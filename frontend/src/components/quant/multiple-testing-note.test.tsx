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

    const note = screen.getByRole('note', { name: '多重检验' })
    expect(note.textContent).toContain('2 个因子的 88 项 IC 检验,合并按 5%(Bonferroni)读取')
    expect(note.textContent).toContain('4 / 88 项检验在族错误率下成立')
    expect(note.textContent).toContain('96 个因子与周期组合里有 8 个读不到 t 值')
    expect(note.textContent).toContain('4 项的绝对值不低于 2')
    expect(note.textContent).toContain('不含之前运行里试过的因子')
  })

  it('shows nothing when the result states no reading', () => {
    render(<MultipleTestingNote result={{ tearsheets: {} }} />)

    expect(screen.queryByRole('note', { name: '多重检验' })).toBeNull()
  })
})
