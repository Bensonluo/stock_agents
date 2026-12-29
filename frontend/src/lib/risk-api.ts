import { request } from './research-api'
import { fetchOrUnreachable } from './api-error'

export type RiskKind = 'confirmed_assumption' | 'historical_correlation' | 'user_stress'
export type RiskTag = { tag: string; label: string; kind: RiskKind; confirmed: boolean; version: number }
export type SharedRisk = { tag: string; label: string; kind: RiskKind; total_weight: string; positions: { symbol: string; weight: string; theses: { id: string; statement: string; watch_item_id: string }[] }[] }
export type Episode = { id: string; opened_at: string; recovered_at: string | null; last_value: string; reminder_item_id: string; evidence?: { threshold?: string; stale_prices?: string[]; positions: { symbol: string; weight: string }[] } }
export type RiskLimit = { id: string; metric: string; scope: string | null; threshold: string; version: number; episodes: Episode[] }
export type Reading = { limit_id: string; value: string; breached: boolean; stale_prices: string[]; priced_as_of: string | null; action: string; episode: Episode | null }
export const kindNames: Record<RiskKind, string> = { confirmed_assumption: '共同业务假设', historical_correlation: '历史相关', user_stress: '人为压力情景' }
const base = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000') + '/api/research'
export async function remove(path: string) { const response = await fetchOrUnreachable(base + path, { method: 'DELETE' }); if (!response.ok) throw new Error('删除失败') }
export const risk = {
  tags: (id: string) => request<{items: RiskTag[]}>(`/research/theses/${encodeURIComponent(id)}/risk-tags`),
  putTag: (id: string, tag: RiskTag) => request(`/research/theses/${encodeURIComponent(id)}/risk-tags`, { ...tag, expected_version: tag.version }),
  removeTag: (id: string, tag: RiskTag) => remove(`/theses/${encodeURIComponent(id)}/risk-tags/${encodeURIComponent(tag.tag)}?expected_version=${tag.version}`),
  shared: (id: string) => request<{items: SharedRisk[]}>(`/research/risk/shared?portfolio_id=${encodeURIComponent(id)}`),
  limits: (id: string) => request<{items: RiskLimit[]}>(`/research/risk-limits?portfolio_id=${encodeURIComponent(id)}`),
  evaluate: (id: string) => request<{items: Reading[]}>('/research/risk-limits/evaluate', { portfolio_id: id }),
  create: (body: unknown) => request('/research/risk-limits', body),
  update: (id: string, threshold: string, version: number) => request(`/research/risk-limits/${encodeURIComponent(id)}`, { threshold, expected_version: version }, 'PUT'),
  removeLimit: (id: string, version: number) => remove(`/risk-limits/${encodeURIComponent(id)}?expected_version=${version}`),
}
