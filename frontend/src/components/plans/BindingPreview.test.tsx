// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { BindingPreview } from './BindingPreview'
import { bindingApi } from '@/lib/binding-api'

vi.mock('@/lib/binding-api', () => ({ bindingApi: { preview: vi.fn(), bind: vi.fn() } }))
vi.mock('@/lib/plans-api', () => ({ newKey: () => 'request-key' }))

const preview = {
  preview_id: 'p1', expires_at: new Date(Date.now() + 1800000).toISOString(), plan: { id: 'plan', version: 2, params: {} },
  account_template: { name: '测试', market: 'us', initial_cash: 1000000 },
  differences: ['impact_coeff', 'turnover_deadband', 'min_trade_notional', 'cash_buffer_pct', 'fit_target_to_capital'].map(field => ({ field, plan_value: 0, account_value: 1, source: '账户', effect: '影响执行' })),
  recompute: { same_input: { experiment_id: 'e1', status: '完成', metrics: {} }, account_conditions: { experiment_id: 'e2', status: '完成', metrics: {}, changes: [] }, blocking: [] as { code: string; detail: string }[] },
  first_effective_trading_day: null, exception_policy: '暂停',
}
beforeEach(() => { vi.clearAllMocks(); vi.mocked(bindingApi.preview).mockResolvedValue(preview) })
async function openPreview() {
  render(<BindingPreview planId="plan" version={2} />)
  fireEvent.click(screen.getByRole('button', { name: '用于模拟跟踪' }))
  fireEvent.change(screen.getByLabelText('账户名称'), { target: { value: '测试' } })
  fireEvent.click(screen.getByRole('button', { name: '生成预览' }))
  await screen.findByText('冲击系数')
}
describe('BindingPreview', () => {
  it('lists five differences and confirms the displayed version and recompute', async () => {
    vi.mocked(bindingApi.bind).mockResolvedValue({ binding: {}, account: { account_id: 'a1' } })
    await openPreview()
    for (const label of ['冲击系数', '换手死区', '最小交易金额', '现金缓冲', '资金适配']) expect(screen.getByText(label)).toBeTruthy()
    fireEvent.click(screen.getByLabelText('首次生效日未知，选择由下一次例行调仓决定'))
    fireEvent.click(screen.getByRole('button', { name: /确认 V2 与复算 e2/ }))
    await waitFor(() => expect(bindingApi.bind).toHaveBeenCalledWith(preview, 'request-key', true))
    expect(await screen.findByRole('link', { name: '查看账户' })).toBeTruthy()
  })
  it('blocks confirmation and cancels without binding', async () => {
    vi.mocked(bindingApi.preview).mockResolvedValue({ ...preview, recompute: { ...preview.recompute, blocking: [{ code: 'data', detail: '数据版本不可用' }] } })
    await openPreview()
    expect((screen.getByRole('button', { name: /确认 V2/ }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: '取消' }))
    expect(bindingApi.bind).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: '用于模拟跟踪' })).toBeTruthy()
  })
})

it('shows synthetic limits, absolute drawdown, currency cost and renewal after expiration', async () => {
  vi.mocked(bindingApi.preview).mockResolvedValue({
    ...preview, expires_at: new Date(Date.now() - 1000).toISOString(),
    parity_coverage: { markets: ['cn', 'us'], limits: 'synthetic only' },
    recompute: { ...preview.recompute, account_conditions: {
      ...preview.recompute.account_conditions,
      changes: [
        { metric: 'costs', before: { total_friction: '0' }, after: { total_friction: '10.1' } },
        { metric: 'deepest_fall', before: '-0.2', after: '-0.3' },
      ],
    } },
  })
  await openPreview()
  expect(await screen.findByText(/预览已过期/)).toBeTruthy()
  expect(screen.getByText(/真实市场执行尚未验证/)).toBeTruthy()
  expect(screen.getByText('20.0000%')).toBeTruthy()
  expect(screen.getByText('10.10 美元')).toBeTruthy()
  fireEvent.click(screen.getByLabelText('首次生效日未知，选择由下一次例行调仓决定'))
  expect(screen.getByRole('button', { name: /确认 V2/ })).toBeDisabled()
  fireEvent.click(screen.getByRole('button', { name: '修改账户条件并重新复算' }))
  expect(screen.getByRole('button', { name: '生成预览' })).toBeEnabled()
})
