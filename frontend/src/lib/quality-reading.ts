export interface QualityRow {
  label: string
  value: string
}

const fixed = (value: unknown, digits: number): string | null =>
  typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : null

// The statement-quality readings a report states for a symbol, each on its own scale:
// the revenue compound growth as a share and operating cash flow as a multiple of net profit.
// A result that states no readings adds no row.
export const qualityReading = (quality: unknown): QualityRow[] => {
  if (quality === null || typeof quality !== 'object') return []
  const block = quality as Record<string, unknown>
  if (block.status !== 'available') return []
  const rows: QualityRow[] = []
  const cagr = fixed(typeof block.revenue_cagr === 'number' ? block.revenue_cagr * 100 : block.revenue_cagr, 1)
  if (cagr !== null) rows.push({ label: '营收复合增速', value: `${cagr}%` })
  const cash = fixed(block.cfo_to_net_income, 2)
  if (cash !== null) rows.push({ label: '经营现金流 / 净利润', value: cash })
  return rows
}
