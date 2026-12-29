// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { AutomationActions } from './AutomationActions'

afterEach(() => {
  vi.unstubAllGlobals()
  sessionStorage.clear()
})
function mount() {
  render(<AutomationActions symbol="A" thesisId="one" period="2026Q3" statement="成本降低" />)
  fireEvent.click(screen.getByText('找反例与核对公告'))
}
it('explains disabled checks without making a second call or filling results', async () => {
  const fetch = vi
    .fn()
    .mockResolvedValue(new Response(JSON.stringify({ detail: { code: 'feature_disabled' } }), { status: 403 }))
  vi.stubGlobal('fetch', fetch)
  mount()
  fireEvent.click(screen.getByRole('button', { name: '查找支持与反例' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('当前未开启')
  expect(screen.getByRole('link', { name: '查看虚构案例' })).toHaveAttribute('href', '/demo/research')
  expect(fetch).toHaveBeenCalledTimes(1)
})
it('reuses the request after a lost acknowledgement and keeps the original announcement period', async () => {
  const run = {
    kind: 'announcement_check',
    id: 'one',
    subject: { period: '2026Q3', thesis_id: 'one' },
    version: 1,
    status: 'completed',
    used: { model_calls: 0, documents: 0, elapsed_seconds: 1 },
    result: { gaps: ['announcement_source_unavailable'] },
  }
  const fetch = vi
    .fn()
    .mockRejectedValueOnce(new TypeError())
    .mockResolvedValueOnce(new Response(JSON.stringify(run)))
  vi.stubGlobal('fetch', fetch)
  mount()
  const button = screen.getByRole('button', { name: '核对公告收入' })
  fireEvent.click(button)
  await screen.findByRole('alert')
  fireEvent.click(button)
  await screen.findByText('尚未接入公告来源')
  fireEvent.change(screen.getByLabelText('报告期'), { target: { value: '2026Q4' } })
  expect(screen.getByText(/2026Q3 营业收入/)).toBeVisible()
  expect(fetch.mock.calls[0][1].body).toEqual(fetch.mock.calls[1][1].body)
  await waitFor(() => expect(sessionStorage.getItem('research.task.one')).toBe('one'))
})
