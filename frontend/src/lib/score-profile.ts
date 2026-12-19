export interface ScorePart {
  label: string
  value: number
}

// One sentence on where a score sits among its parts: which part scores higher and which lower.
// The sentence describes the shape of the four scores and is not a verdict on the stock.
export const scoreProfileZh = (parts: ScorePart[]): string | null => {
  if (parts.length < 2) return null
  const high = parts.reduce((a, b) => (b.value > a.value ? b : a))
  const low = parts.reduce((a, b) => (b.value < a.value ? b : a))
  if (high === low) return null
  return `四项之中，${high.label}得分较高（${high.value} / 100），${low.label}得分较低（${low.value} / 100）。`
}
