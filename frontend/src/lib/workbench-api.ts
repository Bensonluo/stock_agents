import { fetchOrUnreachable } from './api-error'

const base = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000') + '/api/research'

export interface InboxItem {
  id: string
  kind: 'review' | 'data_problem' | 'manual_due' | 'risk_limit'
  status: 'open' | 'snoozed' | 'done'
  rank: number
  group_key: string
  watch_item_id: string | null
  market: string | null
  symbol: string | null
  title: string
  summary: string
  occurred_at: string
  visible_at: string
  snoozed_until: string | null
  affected_count: number
  check_id: string | null
  review_id: string | null
  version?: number
  conditions: { rule?: {metric?: string;unit?: string} | null; id?: string; version?: number; actions?: string[]; status?: string; kind?: string; check_id?: string | null; rule_id: string; target_period: string; outcome: string; value: string | null; difference: string | null }[]
  data_problem: { code: string; since: string; detail: string } | null
  actions: string[]
  evidence?: { portfolio_id?: string; limit_id?: string; positions?: unknown[] }
}

export interface Workbench {
  workspace: { mode: string; writable: boolean }
  empty: boolean
  tracking: { count: number; last_successful_check_at: string | null; checked: number; total: number }
  first_screen: { todos: InboxItem[]; data_problems: { count: number; earliest: InboxItem | null } }
  recent: { reports: { thread_id: string; created_at: string; symbol: string; action: string }[]; watch_items: { id: string; market: string; symbol: string }[] }
  examples: { questions: string[]; fictional_example: { symbol: string; title: string; note: string } }
}
export interface Inbox { items: InboxItem[]; counts: { open: number; snoozed: number; done: number; data_problems: number }; next_cursor: string | null }

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetchOrUnreachable(base + path, init)
  if (!response.ok) throw new Error(`请求失败 (${response.status})`)
  return response.json() as Promise<T>
}
export const getWorkbench = () => request<Workbench>('/workbench')
export const getInbox = (query: string) => request<Inbox>(`/inbox?${query}`)
const post = <T>(path: string, body: object) => request<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
export const snoozeItem = (id: string, until: string, expected_version?: number) => post<{ item: InboxItem }>(`/inbox/${encodeURIComponent(id)}/snooze`, { until, expected_version })
export const recheckItem = (id: string) => post<unknown>(`/watch-items/${encodeURIComponent(id)}/recheck`, {})
