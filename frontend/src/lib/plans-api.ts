import { requestKey } from '@/lib/request-key'
import { apiErrorMessage, fetchOrUnreachable } from './api-error'

const base = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

type Basis = {
  start?: string
  end?: string
  benchmark?: string | null
  market?: string
  panel?: string
  panel_version?: string
  cost_model?: Record<string, unknown>
  formula?: {schema: string; revision?: string}
}
export type ArchiveChoice = {
  name: string; plan_id: string; version: number; experiment_id: string; start?: string; end?: string
}
export type PlanComparison = {
  versions: [number, number]
  experiment_ids: [string | null, string | null]
  differences: Record<string, { before: unknown; after: unknown }>
  metrics: Record<string, {left: string | null; right: string | null; delta: string | null}>
  basis: [Basis, Basis]
  comparable: boolean
  reasons: string[]
  variables: string[]
  single_variable?: string
}

export interface Experiment {
  comparison_basis?: Basis
  id: string
  kind: string
  market: string | null
  membership: unknown
  constituents?: string[] | null
  constituents_as_of?: string | null
  limitations: unknown
  view_only: boolean
}
export interface PlanVersion {
  id: string
  version: number
  params: Record<string, unknown>
  source_experiment_id: string
  experiment_id: string | null
  performance: unknown
  factor_mapping?: { factor: string; name_zh: string | null; direction: string | null; reason: string | null } | null
  source: Experiment | null
  experiment?: Experiment | null
  diff_from_previous: Record<string, { before: unknown; after: unknown }>
}
export interface Plan {
  id: string
  name: string
  current_version: number
  versions: PlanVersion[]
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetchOrUnreachable(`${base}/api/quant${path}`, init)
  if (!response.ok) {
    const body: unknown = await response.clone().json().catch(() => null)
    if (body && typeof body === 'object' && 'detail' in body && body.detail && typeof body.detail === 'object' && 'code' in body.detail && body.detail.code === 'factor_not_registered') throw new Error('因子未注册，不能运行此规则。')
    throw new Error(await apiErrorMessage(response, '请求失败'))
  }
  return response.json() as Promise<T>
}
const post = <T>(path: string, body: unknown) => request<T>(path, {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
})
export const newKey = () => requestKey()
export const plansApi = {
  archives: (q: string, offset: number) =>
    request<{ items: ArchiveChoice[]; has_more: boolean }>(`/plan-archives?q=${encodeURIComponent(q)}&offset=${offset}`),
  list: () => request<{ items: Plan[] }>('/plans'),
  get: (id: string) => request<Plan>(`/plans/${encodeURIComponent(id)}`),
  create: (name: string, source: string, candidate: string | undefined, key: string) =>
    post<Plan>('/plans', { name, source_experiment_id: source, candidate, idempotency_key: key }),
  copy: (id: string, expected: number, name: string, key: string) =>
    post<Plan>(`/plans/${encodeURIComponent(id)}/copy`, { expected_version: expected, name, idempotency_key: key }),
  version: (id: string, expected: number, params: Record<string, unknown>, key: string) =>
    post<Plan>(`/plans/${encodeURIComponent(id)}/versions`, { expected_version: expected, params, idempotency_key: key }),
  compare: (id: string, a: number, b: number) =>
    request<PlanComparison>(`/plans/${encodeURIComponent(id)}/compare?versions=${a},${b}`),
  run: (version: PlanVersion, key: string) => post<{ experiment_id: string }>('/backtest', {
    ...version.params, plan_version_id: version.id, expected_plan_version: version.version, idempotency_key: key,
  }),
}
