// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { ExecutionReview } from './ExecutionReview'
import { reviews, type Reconciliation } from '@/lib/reviews-api'

vi.mock('@/lib/reviews-api', () => ({ reviews: { reconciliation: vi.fn() } }))

const sample: Reconciliation = {
  reference: { status: 'available', reason: null },
  totals: { total: '100', costs: '30', unexecuted: '50', unexplained: '20' },
  days: [{ date: '2026-01-02', reference_equity: '1000', account_equity: '1100', difference: '100', costs: '30', unexecuted: '50', unexplained: '20', reference_target: {}, account_targets: [] }],
  items: [{ date: '2026-01-02', kind: 'unexplained', amount: '20', orders: [], fills: [], reason: 'unknown' }],
  facts: { orders: [], fills: [], traces: [] },
  curve: { dates: ['2026-01-02'], reference: ['1000'], account: ['1100'], markers: [{ date: '2026-01-02', kind: 'version_switch', label: '2' }, { date: '2026-01-02', kind: 'manual_intervention', label: 'manual' }] },
}
beforeEach(() => vi.resetAllMocks())
it('shows the difference parts and event markers', async () => {
  vi.mocked(reviews.reconciliation).mockResolvedValue(sample)
  const { rerender } = render(<ExecutionReview accountId="a" />)
  expect(await screen.findByText(/总差额：100 · 成本：30 · 未执行：50 · 未解释：20/)).toBeTruthy()
  expect(screen.getByText(/版本切换：2/, { selector: 'li' })).toBeTruthy()
  expect(screen.getByText(/人工干预：manual/, { selector: 'li' })).toBeTruthy()
  expect(screen.getByRole('img', { name: '参考与账户权益曲线' })).toBeTruthy()
  rerender(<ExecutionReview accountId="a" version="as_corrected" />)
  expect(screen.getByText('执行记录不随经营条件的更正改变。')).toBeTruthy()
  expect(screen.getByRole('img', { name: '参考与账户权益曲线' })).toBeTruthy()
})
it('states why the reference is unavailable', async () => {
  vi.mocked(reviews.reconciliation).mockResolvedValue({ ...sample, reference: { status: 'reference_unavailable', reason: 'binding_not_found' } })
  render(<ExecutionReview accountId="a" />)
  expect(await screen.findByText(/参考回测不可用：binding_not_found/)).toBeTruthy()
})
it('reads a record in words and states a failed read with a way to retry', async () => {
  const filled = { ...sample, items: [{ date: '2026-01-02', kind: 'unexplained', amount: '20', orders: [{ symbol: 'AAPL', side: 'buy' }], fills: [], reason: 'unknown' }] }
  vi.mocked(reviews.reconciliation).mockRejectedValueOnce(new TypeError('Failed to fetch')).mockResolvedValueOnce(filled)
  render(<ExecutionReview accountId="a" />)
  const alert = await screen.findByRole('alert')
  fireEvent.click(within(alert).getByRole('button', { name: /重试/ }))
  await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
  expect(screen.getByText('订单：1. 代码：AAPL；方向：买入')).toBeTruthy()
})
