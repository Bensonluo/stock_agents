// Links between the two readings of one stock: a holding named in a simulated account or a
// universe can be opened as a research report or as a single-stock backtest.
export const RESEARCH_HREF = '/'

// A symbol is kept as the page that named it wrote it, so the receiving form shows the same code.
export function researchHref(symbol: string): string {
  return `${RESEARCH_HREF}?symbols=${encodeURIComponent(symbol.trim())}`
}

export function backtestHref(symbol: string): string {
  return `/backtest?symbol=${encodeURIComponent(symbol.trim())}`
}

// The first code of a query-string list, upper-cased the way the forms write a code; null when absent.
export function symbolFromSearch(params: URLSearchParams): string | null {
  const raw = (params.get('symbols') ?? params.get('symbol') ?? '').split(',')[0]?.trim().toUpperCase()
  return raw || null
}
