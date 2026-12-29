// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { PlanDetail } from './PlanDetail'
import { SavePlan } from './SavePlan'

const v1 = { id: 'v1', version: 1, params: { rebalance_freq: 'monthly' }, source_experiment_id: 'e1', experiment_id: 'e1', performance: { total_return: 0.1 }, source: { id: 'e1', kind: 'fixed_combination', market: 'us', membership: null, limitations: null, view_only: true }, diff_from_previous: {} }
const v2 = { ...v1, id: 'v2', version: 2, params: { rebalance_freq: 'weekly' }, experiment_id: null, performance: null }
const plan = { id: 'p1', name: '我的方案', current_version: 2, versions: [v1, v2] }
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

it('shows the draft without the earlier performance and compares the cadence', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({ ok: true, json: async () => url.includes('/compare') ? { differences: { rebalance_freq: { before: 'monthly', after: 'weekly' } } } : plan })))
  render(<PlanDetail id="p1" />)
  expect(await screen.findByText('本版尚无回测结果')).toBeTruthy()
  expect(screen.queryByText('{"total_return":0.1}')).toBeNull()
  // The current draft has no experiment, so no number is stated for it.
  expect(screen.queryByText(/本版实验编号/)).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '比较版本' }))
  await waitFor(() => expect(screen.getAllByText('调仓频率').length).toBeGreaterThan(1))
  expect(screen.getByRole('button', { name: '运行本版草稿' })).toBeTruthy()
})

it('edits the cadence into a separate draft', async () => {
  const fetcher = vi.fn(async (_url: string, init?: RequestInit) => ({
    ok: true, json: async () => init?.method === 'POST' ? plan : { ...plan, current_version: 1, versions: [v1] },
  }))
  vi.stubGlobal('fetch', fetcher)
  render(<PlanDetail id="p1" />)
  await screen.findByText('已有本版实验', { exact: false })
  expect(screen.getByText('e1')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('调仓频率'), { target: { value: 'weekly' } })
  fireEvent.click(screen.getByRole('button', { name: '保存为新版本' }))
  await waitFor(() => expect(fetcher.mock.calls.length).toBe(2))
  const payload = JSON.parse(fetcher.mock.calls[1][1]?.body as string)
  expect(payload.expected_version).toBe(1)
  expect(payload.params.rebalance_freq).toBe('weekly')
})

it('runs the selected draft using its own version and parameters', async () => {
  const fetcher = vi.fn(async (_url: string, init?: RequestInit) => ({
    ok: true, json: async () => init?.method === 'POST' ? { experiment_id: 'e2' } : plan,
  }))
  vi.stubGlobal('fetch', fetcher)
  render(<PlanDetail id="p1" />)
  fireEvent.click(await screen.findByRole('button', { name: '运行本版草稿' }))
  await waitFor(() => expect(fetcher.mock.calls.some(([url]) => url.endsWith('/backtest'))).toBe(true))
  const call = fetcher.mock.calls.find(([url]) => url.endsWith('/backtest'))
  const payload = JSON.parse(call?.[1]?.body as string)
  expect(payload.plan_version_id).toBe('v2')
  expect(payload.expected_plan_version).toBe(2)
  expect(payload.rebalance_freq).toBe('weekly')
})

it('states a registered factor mapping and lets the draft run', async () => {
  const factorVersion = { ...v2, params: { factor_rule: 'reversal_5d' }, factor_mapping: { factor: 'reversal_5d', name_zh: '五日反转', direction: 'assumed_higher', reason: null } }
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ ...plan, versions: [v1, factorVersion] }) })))
  render(<PlanDetail id="p1" />)
  expect(await screen.findByText('按单因子横截面选股运行 · 五日反转 · 方向 假定数值越高越优')).toBeTruthy()
  expect(screen.getByRole('button', { name: '运行本版草稿' })).toBeTruthy()
})

it('explains a factor that is not registered', async () => {
  const factorVersion = { ...v2, params: { factor_rule: 'unknown' }, factor_mapping: { factor: 'unknown', name_zh: null, direction: null, reason: 'factor_not_registered' } }
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ ...plan, versions: [v1, factorVersion] }) })))
  render(<PlanDetail id="p1" />)
  expect(await screen.findByText('因子未注册，不能运行此规则。')).toBeTruthy()
  expect(screen.queryByRole('button', { name: '运行本版草稿' })).toBeNull()
})

it('creates a walk-forward candidate draft without presenting its stitched performance', async () => {
  const fetcher = vi.fn(async (_url: string, _init: RequestInit) => ({ ok: true, json: async () => plan }))
  vi.stubGlobal('fetch', fetcher)
  render(<SavePlan experimentId="e1" candidate="defensive" />)
  fireEvent.click(screen.getByRole('button', { name: /从该候选新建方案/ }))
  expect(screen.getByText(/拼接结果不是此方案的业绩/)).toBeTruthy()
  fireEvent.change(screen.getByLabelText('方案名称'), { target: { value: '新草稿' } })
  fireEvent.click(screen.getByRole('button', { name: '确认保存' }))
  await screen.findByText('查看已保存的方案')
  expect(JSON.parse(fetcher.mock.calls[0][1].body as string).candidate).toBe('defensive')
})

it('associates each candidate name label with its own input', () => {
  render(<><SavePlan experimentId="e1" candidate="first" /><SavePlan experimentId="e1" candidate="second" /></>)
  for (const button of screen.getAllByRole('button', { name: /从该候选新建方案/ })) fireEvent.click(button)
  const inputs = screen.getAllByRole('textbox', { name: '方案名称' }) as HTMLInputElement[]
  const labels = screen.getAllByText('方案名称') as HTMLLabelElement[]
  expect(inputs).toHaveLength(2)
  expect(inputs[0].id).not.toBe(inputs[1].id)
  expect(labels[0].control).toBe(inputs[0])
  expect(labels[1].control).toBe(inputs[1])
  fireEvent.change(inputs[1], { target: { value: '第二个方案' } })
  expect(inputs[0].value).toBe('')
  expect(inputs[1].value).toBe('第二个方案')
})

it('keeps the quick result on cancel, then runs a new archived version with the original inputs', async () => {
  const only = { ...plan, current_version: 1, versions: [v1] }
  const draft = { ...v2, params: { ...v1.params, export_inputs: true } }
  const done = { ...draft, experiment_id: 'archived', experiment: { ...v1.source, view_only: false } }
  let completed = false
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => ({
    ok: true, json: async () => {
      if (url.endsWith('/versions')) return { ...plan, versions: [v1, draft] }
      if (url.endsWith('/backtest')) { completed = true; return { experiment_id: 'archived' } }
      return completed ? { ...plan, versions: [v1, done] } : only
    },
  }))
  vi.stubGlobal('fetch', fetcher)
  vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
  render(<PlanDetail id="p1" />)
  const button = await screen.findByRole('button', { name: '另存并重跑，准备模拟' })
  fireEvent.click(button)
  expect(fetcher).toHaveBeenCalledTimes(1)
  fireEvent.click(button)
  await screen.findByRole('button', { name: '用于模拟跟踪' })
  expect(fetcher).toHaveBeenCalledTimes(4)
  expect(JSON.parse(fetcher.mock.calls[1][1]!.body as string)).toMatchObject({
    expected_version: 1, params: { rebalance_freq: 'monthly', export_inputs: true },
  })
  expect(JSON.parse(fetcher.mock.calls[2][1]!.body as string)).toMatchObject({
    plan_version_id: 'v2', expected_plan_version: 2, export_inputs: true,
  })
  expect(v1.params).toEqual({ rebalance_freq: 'monthly' })
})

it('discards a late V1/V2 comparison after switching to V3 and clears on swap', async () => {
  const versions = [v1, v2, { ...v2, id: 'v3', version: 3 }]
  let release!: (value: unknown) => void
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({
    ok: true, json: async () => {
      if (url.endsWith('1,2')) return new Promise((resolve) => { release = resolve })
      if (url.endsWith('1,3')) return { versions: [1, 3], differences: { current: { before: 'v1', after: 'v3' } } }
      return { ...plan, versions, current_version: 3 }
    },
  })))
  render(<PlanDetail id="p1" />)
  const select = await screen.findByLabelText('查看版本')
  fireEvent.change(select, { target: { value: '2' } })
  fireEvent.click(screen.getByRole('button', { name: '比较版本' }))
  await waitFor(() => expect(release).toBeDefined())
  fireEvent.change(select, { target: { value: '3' } })
  fireEvent.click(screen.getByRole('button', { name: '比较版本' }))
  await screen.findByText('current')
  await act(async () => release({ versions: [1, 2], differences: { stale: { before: 1, after: 2 } } }))
  expect(screen.queryByText('stale')).toBeNull()
  expect(screen.getByText('current')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '交换左右' }))
  expect(screen.queryByText('current')).toBeNull()
})
