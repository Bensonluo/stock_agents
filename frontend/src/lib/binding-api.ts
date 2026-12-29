import { apiErrorMessage, fetchOrUnreachable } from './api-error'

const base = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

export interface AccountTemplate { name: string; market: string; initial_cash: number }
export interface BindingPreviewResult {
  preview_id: string
  expires_at: string
  parity_coverage?: { markets: string[]; limits: string }
  plan: { id: string; version: number; params: Record<string, unknown> }
  account_template: AccountTemplate
  differences: { field: string; plan_value: unknown; account_value: unknown; source: string; effect: string }[]
  recompute: {
    same_input: { experiment_id: string | null; status: string; metrics: unknown }
    account_conditions: { experiment_id: string | null; status: string; metrics: unknown; changes: { metric: string; before: unknown; after: unknown }[] }
    blocking: { code: string; detail: string }[]
  }
  first_effective_trading_day: string | null
  effective_day_note?: string
  exception_policy: unknown
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const response = await fetchOrUnreachable(`${base}/api/quant${path}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  if (!response.ok) throw new Error(await apiErrorMessage(response, '请求失败'))
  return response.json() as Promise<T>
}
export type BindingOrigin = {
  plan_id: string; plan_name?: string; plan_version: number
  first_effective_trading_day?: string | null
  differences?: BindingPreviewResult['differences']
}
export const bindingApi = {
  origin: async (accountId: string): Promise<BindingOrigin | null> => {
    const response = await fetchOrUnreachable(`${base}/api/quant/paper-bindings?account_id=${encodeURIComponent(accountId)}`)
    if (!response.ok) throw new Error('模拟来源暂不可用。')
    const data = await response.json() as { items: { binding: BindingOrigin }[] }
    return data.items?.[0]?.binding ?? null
  },
  preview: (planId: string, version: number, template: AccountTemplate, key: string) =>
    post<BindingPreviewResult>('/paper-previews', { plan_id: planId, plan_version: version, account_template: template, idempotency_key: key }),
  bind: (preview: BindingPreviewResult, key: string, unknownDayAccepted: boolean) => post<{ binding: unknown; account: { account_id: string } }>('/paper-bindings', {
    preview_id: preview.preview_id, idempotency_key: key,
    confirmed: { plan_version: preview.plan.version, recompute_experiment_id: preview.recompute.account_conditions.experiment_id, ...(unknownDayAccepted ? { first_effective_day_unknown: '由下一次例行调仓决定' } : {}) },
  }),
}
