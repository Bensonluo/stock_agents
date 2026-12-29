// Shared numeric formatters for the Quant Studio panels. Missing or non-finite values
// render an em dash, so a null placeholder on the wire never surfaces as "NaN"/"null".

export function fmtNum(v: number | null | undefined, digits = 2): string {
  return typeof v === 'number' && Number.isFinite(v) ? v.toFixed(digits) : '—'
}

export function fmtPct(v: number | null | undefined, digits = 2): string {
  return typeof v === 'number' && Number.isFinite(v) ? `${(v * 100).toFixed(digits)}%` : '—'
}

// Thousands-separated money with a fixed two-decimal scale. Pinned to en-US so the
// grouping is deterministic across browser locales; the caller supplies the currency code.
export function fmtMoney(v: number | null | undefined): string {
  return typeof v === 'number' && Number.isFinite(v)
    ? v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : '—'
}

// Splits a free-text ticker list ("aapl, msft  nvda") into uppercased symbols in input
// order, dropping blanks. Deduplication is not applied here on purpose: the caller
// reports an over-long list rather than silently dropping tickers the user typed.
export function parseSymbols(raw: string): string[] {
  return raw
    .split(/[,、，\s]+/)
    .map((s) => s.trim().toUpperCase())
    .filter(Boolean)
}
