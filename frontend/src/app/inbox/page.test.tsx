// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'

const nav = vi.hoisted(() => ({ query: '', push: vi.fn() }))
vi.mock('next/navigation', () => ({ useRouter: () => nav, useSearchParams: () => new URLSearchParams(nav.query) }))
import InboxPage from './page'

const items = Array.from({ length: 8 }, (_, n) => ({ id: `${n}`, kind: n === 0 ? 'data_problem' : 'review', status: 'open', rank: 1, group_key: `${n}`, watch_item_id: `w${n}`, market: 'CN', symbol: '600519', title: `事项 ${n}`, summary: '变化', occurred_at: '2026-01-01', visible_at: '2026-01-01', snoozed_until: null, affected_count: 1, check_id: null, review_id: null, conditions: [{ rule_id: 'r', target_period: '2025', outcome: 'met', value: '0.2', difference: null }], data_problem: n === 0 ? { code: 'missing', since: '2026-01-01', detail: '缺失' } : null, actions: [] }))
beforeEach(() => { nav.query = ''; nav.push.mockReset(); vi.unstubAllGlobals() })
it('lists all eight disclosures and their conditions with recheck', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ items, counts: { open: 8, snoozed: 0, done: 0, data_problems: 1 }, next_cursor: null }) }))
  render(<InboxPage />)
  expect(await screen.findByRole('link', { name: '事项 7' })).toHaveAttribute('href', '/watchlist/w7')
  expect(screen.getAllByText(/2025 · met/)).toHaveLength(8)
  expect(screen.getByText(/数据问题自 2026-01-01/)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: '补查' })).toBeInTheDocument()
})
it('puts filters in the URL and reads them on return', async () => {
  nav.query = 'status=done&kind=review'
  const fetcher = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ items: [], counts: { open: 0, snoozed: 0, done: 0, data_problems: 0 }, next_cursor: null }) })
  vi.stubGlobal('fetch', fetcher); const view = render(<InboxPage />)
  await screen.findByText('没有符合筛选条件的待办。')
  expect(screen.getByLabelText('状态')).toHaveValue('done')
  expect(screen.getByLabelText('类型')).toHaveValue('review')
  fireEvent.change(screen.getByLabelText('类型'), { target: { value: 'data_problem' } })
  expect(nav.push).toHaveBeenCalledWith('/inbox?status=done&kind=data_problem')
  nav.query = 'status=done&kind=data_problem'
  view.rerender(<InboxPage />)
  expect(screen.getByLabelText('类型')).toHaveValue('data_problem')
  nav.query = 'status=done&kind=review'
  view.rerender(<InboxPage />)
  expect(screen.getByLabelText('类型')).toHaveValue('review')
})
it('snoozes an item and reloads the open list', async () => {
  const fetcher = vi.fn().mockResolvedValueOnce({ ok: true, json: async () => ({ items: [items[1]], counts: { open: 1, snoozed: 0, done: 0, data_problems: 0 }, next_cursor: null }) }).mockResolvedValueOnce({ ok: true, json: async () => ({ item: { ...items[1], status: 'snoozed' } }) }).mockResolvedValueOnce({ ok: true, json: async () => ({ items: [], counts: { open: 0, snoozed: 1, done: 0, data_problems: 0 }, next_cursor: null }) })
  vi.stubGlobal('fetch', fetcher); render(<InboxPage />)
  await screen.findByText('事项 1')
  fireEvent.change(screen.getByLabelText('暂缓至'), { target: { value: '2027-01-01T12:00' } })
  fireEvent.click(screen.getByRole('button', { name: '暂缓' }))
  await waitFor(() => expect(screen.queryByText('事项 1')).not.toBeInTheDocument())
  expect(fetcher.mock.calls[1][0]).toContain('/inbox/1/snooze')
})
it('follows the server cursor and retains filters', async () => {
  nav.query = 'kind=review'
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ items: [], counts: { open: 21, snoozed: 0, done: 0, data_problems: 0 }, next_cursor: 'next token' }) }))
  render(<InboxPage />)
  fireEvent.click(await screen.findByRole('button', { name: '下一页' }))
  expect(nav.push).toHaveBeenCalledWith('/inbox?kind=review&cursor=next+token')
})
