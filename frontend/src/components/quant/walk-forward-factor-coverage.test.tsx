// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { WalkForwardFold } from '@/lib/quant-api'
import { WalkForwardFactorCoverage } from './WalkForwardFactorCoverage'

const fold: WalkForwardFold = {
  fold: 0,
  train_start: '2025-01-01', train_end: '2025-05-01',
  test_start: '2025-05-05', test_end: '2025-06-01', purge_bars: 3,
  selected_candidate: 'value', train_sharpe: 1, test_sharpe: 1, test_return: 0.02,
  candidate_eligibility: {
    value: {
      required_history: 60, first_scored_signal: '2025-01-31', scoring_start: '2025-01-01',
      status: 'eligible',
      factor_coverage: {
        basis: 'postprocessed_finite_scores_among_tradable_candidates',
        factors_total: 2, factors_omitted: 0,
        rows: [
          { strategy: 'value', factor: 'roe', observations: 4, zero_denominator_observations: 0,
            min_ratio: 0, min_date: '2025-03-31', min_valid: 0, min_eligible: 8 },
          { strategy: 'value', factor: 'growth', observations: 4, zero_denominator_observations: 4,
            min_ratio: null, min_date: null, min_valid: null, min_eligible: null },
        ],
      },
    },
  },
}

describe('walk-forward factor coverage', () => {
  it('distinguishes zero usable values from an unavailable denominator', () => {
    render(<WalkForwardFactorCoverage folds={[fold]} />)
    expect(screen.getByText(/2025-03-31 有效 0\/8/)).toHaveTextContent('0.0%')
    expect(screen.getByText(/覆盖率无法计算/)).toHaveTextContent('4 次无可交易标的')
    expect(screen.getByText(/不能直接认定为源数据缺失/)).toBeInTheDocument()
  })

  it('keeps old reports readable', () => {
    const { container } = render(<WalkForwardFactorCoverage folds={[{ ...fold, candidate_eligibility: undefined }]} />)
    expect(container).toBeEmptyDOMElement()
  })
})
