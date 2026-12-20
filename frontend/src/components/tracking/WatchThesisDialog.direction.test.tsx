// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { WatchThesisDialog } from './WatchThesisDialog'
import { request, research } from '@/lib/research-api'

vi.mock('@/lib/research-api', () => ({
  research: { prefill: vi.fn() }, request: vi.fn(), newKey: () => 'key', marketFor: () => 'US',
  decimalValid: () => true, isoDate: () => null,
}))
vi.mock('@/lib/research-zh', () => ({ researchZh: (s: string) => s }))

it('requires explicit direction confirmation rather than saving the report proposal', async () => {
  vi.mocked(research.prefill).mockResolvedValue({ statement: 'reason', counter_evidence: [], conditions: [], source: { thread_id: 'r', action: 'buy', observed_at: null, formula_version: null } })
  vi.mocked(request).mockResolvedValue({})
  render(<WatchThesisDialog symbol="ABC" threadId="r" onClose={() => {}} />)
  expect(await screen.findByText(/报告方向提议：buy/)).toBeTruthy()
  fireEvent.click(screen.getByText('确认关注'))
  await waitFor(() => expect(request).toHaveBeenCalledWith('/research/watch-items', expect.objectContaining({ direction: null, horizon_bars: null })))
})

it('saves the user-confirmed direction, horizon and benchmark', async () => {
  vi.mocked(request).mockClear()
  vi.mocked(research.prefill).mockResolvedValue(null)
  render(<WatchThesisDialog symbol="ABC" threadId={null} onClose={() => {}} />)
  fireEvent.change(screen.getByLabelText('确认方向'), { target: { value: 'up' } })
  fireEvent.change(screen.getByLabelText('观察期（交易日）'), { target: { value: '30' } })
  fireEvent.change(screen.getByLabelText('基准代码（可选）'), { target: { value: 'IDX' } })
  fireEvent.click(screen.getByText('确认关注'))
  await waitFor(() => expect(request).toHaveBeenCalledWith('/research/watch-items', expect.objectContaining({ direction: 'up', horizon_bars: 30, benchmark: 'IDX' })))
})
