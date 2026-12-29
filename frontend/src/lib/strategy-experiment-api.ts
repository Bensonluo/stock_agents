import { requestKey } from '@/lib/request-key'
import { apiErrorMessage, fetchOrUnreachable } from './api-error'

const base = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
const url = `${base}/api/research/automations`
export type ExperimentPlan = {
  idea: string; strategy: string; universe: string[]; qualitative: string[]
  whitelist: unknown; target: string; control: unknown; visible_data: unknown; cost_assumptions: unknown
  metrics: string[]; held_out_segment: unknown; param_sets: unknown[]
  parallel: number; budget: { param_sets: number; parallel: number; seconds: number }
}
export type ExperimentRun = {
  id: string; version: number; status: string; stop_reason: string | null
  used: { param_sets?: number; parallel_reached?: number }
  evidence: Record<string, unknown>
  result: { candidates?: Candidate[]; chosen?: number | null; held_out?: unknown; missing?: string[] } | null
}
export type Candidate = { index: number; status: string; params: unknown; reason?: string | null; in_sample?: unknown }
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetchOrUnreachable(`${url}${path}`, init)
  if (!response.ok) throw new Error(await apiErrorMessage(response, '请求失败'))
  return response.json() as Promise<T>
}
function post<T>(path: string, body: unknown) {
  return request<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
}
export const experimentApi = {
  plan: (idea: string, experiment_id: string, structured: unknown) => post<ExperimentPlan>('/strategy-experiment/plan', { idea, experiment_id, structured }),
  start: (experiment_id: string, plan: ExperimentPlan) => post<ExperimentRun>('', { kind: 'strategy_experiment', subject: { experiment_id, plan, confirmed: true, qualitative_confirmed: true }, expected_version: 0, idempotency_key: requestKey() }),
  get: (id: string) => request<ExperimentRun>(`/${encodeURIComponent(id)}`),
  cancel: (run: ExperimentRun) => post<ExperimentRun>(`/${encodeURIComponent(run.id)}/cancel`, { expected_version: run.version, idempotency_key: requestKey() }),
}
