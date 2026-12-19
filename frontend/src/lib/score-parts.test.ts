import { describe, expect, it } from 'vitest'
import { readScorePart } from './score-parts'

describe('readScorePart', () => {
  it('reads a component stated under its own key', () => {
    expect(readScorePart({ growth: { score: 80, rating: 'excellent', details: { revenue_growth: 0.117 } } }, 'growth')).toEqual({
      score: 80,
      rating: 'excellent',
      details: { revenue_growth: 0.117 },
    })
  })

  it('reads a component the report states flat: the rating, its score and its details beside it', () => {
    expect(
      readScorePart(
        { valuation: 'very_poor', valuation_score: 10, valuation_details: { pe_ratio: 36.59 } },
        'valuation',
      ),
    ).toEqual({ score: 10, rating: 'very_poor', details: { pe_ratio: 36.59 } })
  })

  it('states nothing for a component the report carries no score of', () => {
    expect(readScorePart({ valuation: 'N/A' }, 'valuation')).toBeNull()
    expect(readScorePart({}, 'growth')).toBeNull()
    expect(readScorePart({ growth: { score: null } }, 'growth')).toBeNull()
  })
})
