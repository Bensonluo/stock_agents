import { fetchOrUnreachable } from './api-error'

const BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

export type TraceReason = { code: string; detail: string }
export type Deviation = {
  symbol: string
  target_weight: string | null
  allocated_shares: number | null
  final_shares: number | null
  reasons: TraceReason[]
  status: 'explained' | 'pending_review'
}
export type RunTraceRecord = {
  plan_version?: number | null
  explanations?: Deviation[]
  cycle_date: string
  kind: string
  status: string
  rerun_count: number
  time_precision?: string
  pending_review?: boolean
  data_cutoff: string | null
  signal_cutoff_at: string | null
  target: Record<string, string> | null
  constrained_target: Record<string, string> | null
  intended_orders: unknown[]
  rejects: unknown[]
  fills: unknown[]
  close_marks: unknown[]
  manual_interventions: unknown[]
}

async function get<T>(accountId: string, resource: string): Promise<T> {
  const response = await fetchOrUnreachable(`${BASE}/api/quant/oms/accounts/${encodeURIComponent(accountId)}/${resource}`)
  if (!response.ok) throw new Error('加载运行记录失败')
  return response.json() as Promise<T>
}
export const fetchTraces = (id: string) => get<{ traces: RunTraceRecord[] }>(id, 'trace')
export const fetchDeviations = (id: string, date = '') =>
  get<{ deviations: Deviation[]; pending_review: boolean }>(
    id, `deviations${date ? `?date=${encodeURIComponent(date)}` : ''}`
  )
