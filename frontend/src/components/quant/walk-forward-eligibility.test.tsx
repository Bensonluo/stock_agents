// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { WalkForwardEligibilityNote } from './WalkForwardPanel'
import type { WalkForwardFold } from '@/lib/quant-api'

const fold: WalkForwardFold = {
  fold: 0,
  train_start: '2025-01-01',
  train_end: '2025-06-01',
  test_start: '2025-06-06',
  test_end: '2025-08-06',
  purge_bars: 5,
  selected_candidate: null,
  train_sharpe: null,
  test_sharpe: null,
  test_return: null,
  status: 'no_eligible_candidate',
  candidate_eligibility: {
    dual_momentum: {
      required_history: 258,
      first_scored_signal: null,
      scoring_start: '2025-01-01',
      status: 'insufficient_history',
    },
  },
}

describe('walk-forward candidate eligibility', () => {
  it('explains why the fold is absent from the curve', () => {
    render(<WalkForwardEligibilityNote folds={[fold]} />)
    expect(screen.getByRole('note', { name: '候选参评情况' })).toHaveTextContent('1 折没有可排名候选')
    expect(screen.getByText(/dual_momentum/)).toHaveTextContent('历史长度不足')
    expect(screen.getByText(/dual_momentum/)).toHaveTextContent('258')
  })

  it('keeps older responses readable', () => {
    const oldFold = { ...fold, candidate_eligibility: undefined }
    const { container } = render(<WalkForwardEligibilityNote folds={[oldFold]} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('shows when and where data became unavailable', () => {
    const failedFold: WalkForwardFold = {
      ...fold,
      candidate_eligibility: {
        composite: {
          required_history: 258,
          first_scored_signal: '2025-01-30',
          scoring_start: '2025-01-01',
          status: 'missing_factor_data',
          invalid_count: 3,
          first_invalid: {
            date: '2025-03-31',
            strategy: 'fundamental',
            status: 'missing_factor_data',
            missing_factors: ['quality_roe_ttm'],
          },
        },
      },
    }
    render(<WalkForwardEligibilityNote folds={[failedFold]} />)
    const note = screen.getByRole('note', { name: '候选参评情况' })
    expect(note).toHaveTextContent('首次异常 2025-03-31')
    expect(note).toHaveTextContent('策略 fundamental')
    expect(note).toHaveTextContent('缺失因子 quality_roe_ttm')
    expect(note).toHaveTextContent('共 3 次异常信号')
  })

  it('does not invent missing factors when the source only reports missing fundamentals', () => {
    const failedFold: WalkForwardFold = {
      ...fold,
      candidate_eligibility: {
        value: {
          required_history: 60,
          first_scored_signal: '2025-01-30',
          scoring_start: '2025-01-01',
          status: 'missing_fundamentals',
          invalid_count: 1,
          first_invalid: {
            date: '2025-03-31',
            strategy: 'value',
            status: 'missing_fundamentals',
            missing_factors: [],
          },
        },
      },
    }
    render(<WalkForwardEligibilityNote folds={[failedFold]} />)
    const note = screen.getByRole('note', { name: '候选参评情况' })
    expect(note).toHaveTextContent('缺少基本面数据')
    expect(note).not.toHaveTextContent('缺失因子')
  })
})
