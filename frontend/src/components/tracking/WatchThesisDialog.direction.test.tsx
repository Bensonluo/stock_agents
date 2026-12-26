// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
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

it('takes focus when it opens, closes on Escape and hands focus back', async () => {
  vi.mocked(research.prefill).mockResolvedValue({ statement: 'reason', counter_evidence: [], conditions: [], source: { thread_id: 'r', action: 'buy', observed_at: null, formula_version: null } })
  function Report() {
    const [open, setOpen] = useState(false)
    return <>{open && <WatchThesisDialog symbol="ABC" threadId="r" onClose={() => setOpen(false)} />}<button type="button" onClick={() => setOpen(true)}>关注这条判断</button></>
  }
  render(<Report />)
  const opener = screen.getByText('关注这条判断', { selector: 'button' })
  opener.focus()
  fireEvent.click(opener)
  const dialog = await screen.findByRole('dialog')
  expect(document.activeElement).toBe(dialog.firstElementChild)
  // Tab turns back from the last control to the first instead of leaving the dialog.
  screen.getByText('关闭', { selector: 'button' }).focus()
  fireEvent.keyDown(dialog, { key: 'Tab' })
  expect(document.activeElement).toBe(screen.getByLabelText('候选理由'))
  fireEvent.keyDown(dialog, { key: 'Tab', shiftKey: true })
  expect(document.activeElement).toBe(screen.getByText('关闭', { selector: 'button' }))
  fireEvent.keyDown(dialog, { key: 'Escape' })
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(document.activeElement).toBe(opener)
})
