import { requestKey } from '@/lib/request-key'
import { apiErrorMessage, fetchOrUnreachable } from './api-error'

const base = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000') + '/api'
export type Workspace = { mode: 'single' | 'shared'; writable: boolean; workspace_id: string | null }
export type Condition = { key: string; label: string; kind: 'metric' | 'manual'; metric: string | null; operator: string | null; threshold: string | null; target_period: string | null; unit: string | null; basis: string | null; availability: string }
export type RuleInput = { kind: 'metric'; metric: string; operator: string; threshold: string; target_period: string | null; deadline_at: string | null } | { kind: 'manual'; due_at: string | null; note?: string }
export type Prefill = { margin_source?: string; statement: string | null; counter_evidence: string[]; conditions: Condition[]; source: { thread_id: string; action: string | null; observed_at: string | null; formula_version: string | null } }
export type WatchItem = { id: string; market: string; symbol: string; status: string; source_thread_id: string | null; created_at: string; updated_at: string; latest_thesis?: Thesis | null; latest_rule?: Rule | null; last_check?: Check | null; open_reviews?: number }
export type Thesis = { id: string; version: number; statement: string; counter_evidence: string[]; source_thread_id: string | null }
export type Rule = { deadline_at?: string | null; note?: string | null; id: string; version: number; kind: string; metric: string | null; operator: string | null; threshold: string | null; unit: string | null; basis: string | null; target_period: string | null }
export type Check = { id: string; rule_version_id: string; outcome: string; target_period: string | null; evidence: { value: string | null; disclosed_at: string | null; obtained_at: string | null; revision: string | null; previous_quarter_difference?: string | null; previous_quarter?: { period: string; value: string; revision: string | null; disclosed_at: string | null } | null; previous_quarter_unavailable?: 'first_quarter_of_record' | 'not_visible_at_check' | 'not_comparable' | null } | null; difference: string | null; reason: string | null; checked_at: string; superseded_by: string | null }
export type Review = { id: string; check_id: string; action: string; reason: string | null; item_version: number; effective_at: string; created_at: string }
export type ReviewTask = {
  id: string; version: number; status: string; kind: string; check_id: string | null; target_period: string
  actions: string[]; outcome: string; rule_id: string; reason?: string; review?: {reason: string}
  rule?: Pick<Rule, 'operator' | 'metric' | 'threshold' | 'version'> & { unit?: string | null }; value?: string | null
}
export type Detail = { tasks?: ReviewTask[]; watch_item: WatchItem; thesis: Thesis | null; rule: Rule | null; theses: Thesis[]; checks: Check[]; reviews: Review[]; reports: { thread_id: string; created_at: string; action: string | null; source: string | null }[] }
const object = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v)
export function readWorkspace(v: unknown): Workspace | null {
  if (!object(v) || (v.mode !== 'single' && v.mode !== 'shared') || typeof v.writable !== 'boolean' || !(typeof v.workspace_id === 'string' || v.workspace_id === null)) return null
  return v as Workspace
}
export function readPrefill(v: unknown): Prefill | null {
  if (!object(v) || !Array.isArray(v.conditions) || !Array.isArray(v.counter_evidence) || !object(v.source)) return null
  return { ...v, conditions: v.conditions.filter((c: unknown) => object(c) && typeof c.key === 'string' && typeof c.label === 'string').slice(0, 3) } as Prefill
}
export function readDetail(v: unknown): Detail | null {
  if (!object(v) || !object(v.watch_item) || typeof v.watch_item.id !== 'string' || !Array.isArray(v.theses) || !Array.isArray(v.checks) || !Array.isArray(v.reviews) || !Array.isArray(v.reports)) return null
  return v as Detail
}
export function readItems(v: unknown): WatchItem[] | null {
  if (!object(v) || !Array.isArray(v.items)) return null
  return v.items.filter((item: unknown) => object(item) && typeof item.id === 'string' && typeof item.symbol === 'string') as WatchItem[]
}
export class ResearchError extends Error {
  constructor(message: string, public status: number, public detail: unknown) { super(message) }
}
export async function request<T>(path: string, body?: unknown, method = body === undefined ? 'GET' : 'POST'): Promise<T> {
  const res = await fetchOrUnreachable(`${base}${path}`, { method, ...(body === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) })
  if (!res.ok) {
    const copy = res.clone()
    const data = await copy.json().catch(() => null)
    const detail = object(data) ? data.detail : null
    const message = res.status === 403 ? '当前环境不保存个人记录' : res.status === 409 ? '记录已变化，请比较后重试' : res.status === 422 ? '输入不符合要求，请检查后重试' : await apiErrorMessage(res, '请求失败')
    throw new ResearchError(message, res.status, detail)
  }
  return res.json() as Promise<T>
}
export const research = {
  workspace: async () => readWorkspace(await request<unknown>('/research/workspace')),
  prefill: async (thread_id: string, symbol: string) => readPrefill(await request<unknown>('/research/prefill', { thread_id, symbol })),
  list: async (status: string) => readItems(await request<unknown>(`/research/watch-items${status ? `?status=${encodeURIComponent(status)}` : ''}`)),
  detail: async (id: string) => readDetail(await request<unknown>(`/research/watch-items/${encodeURIComponent(id)}`)),
}
export const decimalValid = (value: string) => /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(value.trim())
export const newKey = () => requestKey()
export const marketFor = (symbol: string) => /^\d{6}$/.test(symbol) ? 'CN' : /(?:\.HK|^\d{4,5}$)/i.test(symbol) ? 'HK' : 'US'
export const isoDate = (value: string) => value ? new Date(`${value}T00:00:00Z`).toISOString() : null

/** Convert typed percentages by moving the decimal point, without a floating-point round-trip. */
export function marginRatio(input: string): string | null {
  const value = input.trim()
  if (!/^\d{1,3}(?:\.\d{1,8})?$/.test(value) || Number(value) > 100) return null
  const [integer, fraction = ''] = value.split('.')
  const digits = String(Number(integer)).padStart(3, '0')
  return digits.slice(0, -2) + '.' + digits.slice(-2) + fraction
}
