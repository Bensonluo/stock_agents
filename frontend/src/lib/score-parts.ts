export interface ScorePartReading {
  score: number
  rating: string | null
  details: Record<string, unknown>
}

export const SCORE_PARTS = [
  { key: 'profitability', label: '盈利能力' },
  { key: 'valuation', label: '估值' },
  { key: 'financial_health', label: '财务健康' },
  { key: 'growth', label: '成长' },
]

const record = (value: unknown): Record<string, unknown> =>
  value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {}

// A report states a component score in one of two shapes: nested under its own key
// (growth: {score, rating, details}), or flat beside it (valuation: the rating,
// valuation_score, valuation_details). Both are read the same way.
export const readScorePart = (block: Record<string, unknown>, key: string): ScorePartReading | null => {
  const nested = record(block[key])
  if (typeof nested.score === 'number') {
    return {
      score: nested.score,
      rating: typeof nested.rating === 'string' ? nested.rating : null,
      details: record(nested.details),
    }
  }
  const flat = block[`${key}_score`]
  if (typeof flat !== 'number') return null
  return {
    score: flat,
    rating: typeof block[key] === 'string' ? block[key] : null,
    details: record(block[`${key}_details`]),
  }
}
