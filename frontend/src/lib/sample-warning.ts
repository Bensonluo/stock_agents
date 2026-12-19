// The note a paper account's benchmark comparison states when few returns overlap.
// The backend states it in English with the count; the page restates the count in Chinese.

interface BenchmarkComparisonLike {
  sample_warning?: string | null
  overlap_observations?: number | null
}

export function sampleWarningZh(
  comparison: BenchmarkComparisonLike | null | undefined
): string | null {
  if (!comparison?.sample_warning) return null
  const count = comparison.overlap_observations
  const counted =
    typeof count === 'number' && Number.isFinite(count) && count >= 0 ? `只有 ${count} 个` : '还不多'
  return `与基准重叠的收益区间${counted},相对风险比率要等记录更长时才趋于稳定。`
}
