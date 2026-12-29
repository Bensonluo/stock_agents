import { requestKey } from '@/lib/request-key'
import { fetchOrUnreachable } from './api-error'

const base = `${process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'}/api/portfolio`

export type Position = { symbol: string; weight: string }
export type Book = { id: string; kind: 'watchlist' | 'observation' | 'paper'; name?: string; market?: string; currency?: string | null; version?: number; positions?: (Position & { shares?: number; last_price?: number; updated_at?: string })[]; symbols?: string[]; cash?: number; unpriced?: string[]; price_time_reason?: string }
export type Risk = { industry_weights: Record<string, string>; cash: string; concentration: string; volatility: number | null; correlation: number | null; risk_unavailable_reason: string | null; stress_impacts: { sector: string; impact: string }[]; top_five_holdings: Position[]; largest_single_weight: string; unclassified_share: string }
export type Preview = { scenario_id: string | null; before: Risk | null; after: Risk | null; coverage: { common_valid_days: number; window_days: number; missing_prices: { symbol: string; as_of: string | null; weight: string }[]; unclassified: Position[]; price_reason: string | null } | null; refusals: { code: string; field: string; message: string }[] }

export async function portfolioRequest<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetchOrUnreachable(`${base}${path}`, { method, headers: { 'Content-Type': 'application/json' }, ...(body ? { body: JSON.stringify(body) } : {}) })
  if (!response.ok) {
    const value = await response.json().catch(() => ({}))
    throw value.detail || { code: 'request_failed' }
  }
  return response.status === 204 ? undefined as T : response.json()
}
export const key = () => requestKey()
