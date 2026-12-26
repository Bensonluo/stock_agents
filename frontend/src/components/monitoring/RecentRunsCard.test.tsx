// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { HistoryListItem } from '@/lib/utils'
import { RecentRunsCard } from './RecentRunsCard'
import { monitorHref, resultHref } from '@/lib/result-mode'
import { API } from '@/lib/utils'

vi.mock('@/lib/utils', () => ({
  API: { getHistory: vi.fn() },
  cn: (...parts: unknown[]) => parts.filter(Boolean).join(' '),
}))

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn() }),
}))

const item = (thread_id: string, status: string, query: string, updated_at: string): HistoryListItem => ({
  id: 1,
  thread_id,
  symbols: ['600519'],
  query,
  status,
  created_at: updated_at,
  updated_at,
  execution_time: 0,
})

const getHistory = vi.mocked(API.getHistory)

describe('RecentRunsCard', () => {
  beforeEach(() => {
    getHistory.mockReset()
  })

  it('names a monitor by the run id prefix', () => {
    expect(monitorHref('react-abc')).toBe('/monitoring?thread_id=react-abc&mode=react')
    expect(monitorHref('workflow-abc')).toBe('/monitoring?thread_id=workflow-abc')
    expect(resultHref('react-abc')).toBe('/result?thread_id=react-abc&mode=react')
    expect(resultHref('workflow-abc')).toBe('/result?thread_id=workflow-abc')
  })

  it('lists the latest runs with the running ones first, linking a live run to its monitor and an ended one to its report', async () => {
    getHistory.mockResolvedValue({
      items: [
        item('workflow-1', 'completed', '贵州茅台怎么样', '2026-12-26T10:00:00Z'),
        item('react-2', 'running', '对比 600519 和 000858', '2026-12-26T09:00:00Z'),
      ],
      total: 2,
      page: 1,
      page_size: 8,
      has_more: false,
    })
    render(<RecentRunsCard />)

    const rows = await screen.findAllByRole('link')
    expect(rows.map((row) => row.getAttribute('href'))).toEqual([
      '/monitoring?thread_id=react-2&mode=react',
      '/result?thread_id=workflow-1',
    ])
    expect(rows[0]).toHaveTextContent('运行中')
    expect(rows[1]).toHaveTextContent('已完成')
    expect(getHistory).toHaveBeenCalledWith(1, 8)
  })

  it('says so when there is no run yet', async () => {
    getHistory.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 8, has_more: false })
    render(<RecentRunsCard />)

    expect(await screen.findByText('还没有运行记录。')).toBeInTheDocument()
    expect(screen.queryByRole('link')).toBeNull()
  })

  it('states a failed read and reads again on retry', async () => {
    getHistory.mockRejectedValueOnce(new Error('后端暂时连不上'))
    render(<RecentRunsCard />)

    expect(await screen.findByRole('alert')).toHaveTextContent('后端暂时连不上')
    getHistory.mockResolvedValue({
      items: [item('workflow-1', 'failed', '', '2026-12-26T10:00:00Z')],
      total: 1,
      page: 1,
      page_size: 8,
      has_more: false,
    })
    fireEvent.click(screen.getByRole('button', { name: '重试' }))

    expect(await screen.findByRole('link')).toHaveTextContent('600519')
    expect(screen.getByRole('link')).toHaveAttribute('href', '/result?thread_id=workflow-1')
  })
})
