import { request, type ReviewTask } from './research-api'

export type Dimension = { status: string; reason: string | null; benchmark: unknown; window: unknown; data_quality: string; sample_count: number; [key: string]: unknown }
export type ReviewDetail = {
  task?: ReviewTask; can_continue?: boolean; thesis_id?: string; superseded_by?: string
  actions?: {action: string; reason: string; created_at: string}[]
  check_id: string; symbol: string; readings: Record<'visible_then' | 'as_corrected', Dimension> & {corrected_original?: Dimension}; version_dimensions?: Record<'visible_then' | 'as_corrected', Record<'direction' | 'relative', Dimension>>; dimensions: Record<'direction' | 'relative' | 'strategy' | 'execution', Dimension> }
export type TimelineItem = { id: string; kind: string; at: string; symbol: string; summary: string; href: string }
export type Preferences = { horizons: string[]; metrics: string[]; topics: string[] }
export type PreferenceResponse = { preferences: Preferences | null; version: number }
export type MonthlyReport = {
  items: MonthlyItem[]
  counts?: Record<'initial'|'revised'|'updates'|'met'|'not_met'|'unresolved'|'handled'|'handled_old'|'manual'|'coverage',number>
  excluded?: number
  patterns?: {metric:string; operator:string; basis:string; total:number; not_met:number; periods:number; href:string}[]
  paper?: {count:number; examples:{symbol:string;day:string;href:string}[]} | null
  completion?: {eligible:number; completed:number; observations:{id:string;at:string;completed:boolean;elapsed_seconds:number|null;href:string}[]}
}
export type MonthlyItem = { outcome?:string; period?:string; flip?:boolean; handled_at?:string; reason?:string; value?:string; threshold?:string; operator?:string; unit?:string; difference?:string; symbol: string; statement: string; at: string; counter_evidence: string[]; sample_scope: { watch_items: number }; href: string }
export type Reconciliation = {
  reference: { status: string; reason: string | null }
  comparison_reason?: string | null
  comparability?: { corporate_actions: string; adjustment: string }
  totals: { total: string | null; costs: string | null; unexecuted: string | null; unexplained: string | null }
  days: { date: string; reference_equity: string | null; account_equity: string | null; difference: string | null; costs: string | null; unexecuted: string | null; unexplained: string | null; reference_target: unknown; account_targets: unknown }[]
  items: { date: string; kind: string; amount: string; orders: unknown[]; fills: unknown[]; reason: string | null }[]
  facts: { orders: unknown[]; fills: unknown[]; traces: unknown[] }
  curve: { dates: string[]; reference: (string | null)[]; account: (string | null)[]; markers: { date: string; kind: string; label: string }[] }
}

export const reviews = {
  timeline: (params: URLSearchParams) => request<{ items: TimelineItem[]; next_cursor: string | null }>(`/research/reviews/timeline?${params}`),
  detail: (id: string) => request<ReviewDetail>(`/research/reviews/${encodeURIComponent(id)}`),
  reconciliation: (accountId: string, params = new URLSearchParams()) => request<Reconciliation>(`/research/reviews/accounts/${encodeURIComponent(accountId)}/reconciliation?${params}`),
  monthly: (month: string) => request<MonthlyReport>(`/research/reviews/monthly?month=${encodeURIComponent(month)}`),
  preferences: () => request<PreferenceResponse>('/research/preferences'),
  save: (data: Preferences, expected_version: number) => request<PreferenceResponse>('/research/preferences', { ...data, expected_version }, 'PUT'),
  clear: (version: number) => request<PreferenceResponse>(`/research/preferences?expected_version=${version}`, undefined, 'DELETE'),
}
