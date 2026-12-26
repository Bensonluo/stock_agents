// @vitest-environment jsdom
// Component-level lock for the history page (iteration 153): renders the
// SQLite-persisted record list, gates 查看报告 links to completed records
// only, wires the search box to the search endpoint (submit-gated — no
// debounce, deterministic), and surfaces the client fallback error when the
// list request rejects.
// Iteration 172: react-prefixed records must link to the ReAct result view
// (mode=react — same discrimination as the home page's viewHistory), and
// each row gains an inline delete (confirm-gated, list+stats refresh).
//
// Mock convention (established in signal-quality-card.test.tsx): @/lib/utils
// is a dual-purpose module (API client + shadcn cn()) — an integral module
// mock starves Card/Label/Button of cn before the first assertion, so we
// partially mock: spread the actual module and override only the four API
// methods this page calls (getHistory / searchHistory / getHistoryStats /
// deleteHistory).
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

// vi.mock factories are hoisted above every const — the shared spies must be
// created hoisted too or the factory reads them before initialization.
const getHistory = vi.hoisted(() => vi.fn())
const searchHistory = vi.hoisted(() => vi.fn())
const getHistoryStats = vi.hoisted(() => vi.fn())
const deleteHistory = vi.hoisted(() => vi.fn())
const researchRequest = vi.hoisted(() => vi.fn())
vi.mock('@/lib/research-api', () => ({ request: researchRequest }))

vi.mock('@/lib/utils', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/utils')>()
  return {
    ...actual,
    API: {
      ...actual.API,
      getHistory,
      searchHistory,
      getHistoryStats,
      deleteHistory,
    },
  }
})

import HistoryPage from './page'
import type { HistoryListItem } from '@/lib/utils'

const item = (over: Pick<HistoryListItem, 'thread_id' | 'symbols' | 'query' | 'status' | 'execution_time' | 'created_at'>): HistoryListItem => ({
  id: 1,
  updated_at: over.created_at,
  ...over,
})

const LIST_RESPONSE = {
  items: [
    item({ thread_id: 't-001', symbols: ['AAPL'], query: '苹果财报分析', status: 'completed', execution_time: 83.2, created_at: '2026-09-28T10:00:00Z' }),
    item({ thread_id: 't-002', symbols: ['600000'], query: '浦发银行基本面', status: 'failed', execution_time: 12.4, created_at: '2026-09-28T11:00:00Z' }),
  ],
  total: 2,
  page: 1,
  page_size: 20,
  has_more: false,
}

beforeEach(() => {
  getHistory.mockReset()
  searchHistory.mockReset()
  getHistoryStats.mockReset()
  deleteHistory.mockReset()
  researchRequest.mockReset()
  // A record with a derived watch item: its confirmation offers both choices.
  researchRequest.mockResolvedValue({ watch_items: [{ id: 'w-1', symbol: 'AAPL' }], theses: 1, rules: 1, checks: 2 })
  getHistory.mockResolvedValue(LIST_RESPONSE)
  getHistoryStats.mockResolvedValue({
    total_analyses: 12, completed: 10, failed: 2, pending: 0, running: 0,
  })
})

describe('HistoryPage record list', () => {
  it('filters the list by a status the statistics hold a record of', async () => {
    getHistory.mockResolvedValue({ ...LIST_RESPONSE, items: [LIST_RESPONSE.items[1]] })
    render(<HistoryPage />)

    const failed = await screen.findByRole('button', { name: /失败 2/ })
    expect(screen.queryByRole('button', { name: /失败 0/ })).toBeNull()
    fireEvent.click(failed)
    await waitFor(() => expect(getHistory).toHaveBeenLastCalledWith(1, 20, 'failed'))
    expect(await screen.findByText('浦发银行基本面')).toBeInTheDocument()
    expect(screen.queryByText('苹果财报分析')).toBeNull()
    expect(failed).toHaveAttribute('aria-pressed', 'true')

    fireEvent.click(screen.getByRole('button', { name: /已完成 10/ }))
    await waitFor(() => expect(getHistory).toHaveBeenLastCalledWith(1, 20, 'completed'))
  })

  it('states an empty status in its own words', async () => {
    getHistory.mockResolvedValue({ ...LIST_RESPONSE, items: [], total: 0, has_more: false })
    render(<HistoryPage />)
    fireEvent.click(await screen.findByRole('button', { name: /失败 2/ }))
    expect(await screen.findByText('没有失败的记录')).toBeInTheDocument()
  })

  it('renders records with localized statuses and gates links to completed only', async () => {
    render(<HistoryPage />)

    expect(await screen.findByText('苹果财报分析')).toBeInTheDocument()
    expect(screen.getByText('浦发银行基本面')).toBeInTheDocument()

    // 状态走共享词表：已完成 / 失败
    expect(screen.getByText('已完成')).toBeInTheDocument()
    expect(screen.getByText('失败')).toBeInTheDocument()

    // 统计行渲染
    expect(screen.getByText(/共 12 条记录/)).toBeInTheDocument()

    // 只有 completed 记录能进结果页
    const links = screen.getAllByRole('link', { name: /查看报告/ })
    expect(links).toHaveLength(1)
    expect(links[0]).toHaveAttribute('href', '/result?thread_id=t-001')
    // The time of a run reads to the minute, then how long the run took.
    expect(screen.getByText(/\d{4}\/\d{2}\/\d{2} \d{2}:\d{2} · 耗时 1 分 23 秒/)).toBeInTheDocument()

    expect(getHistory).toHaveBeenCalledWith(1, 20, '')
  })

  it('says a run time was not kept, instead of stating a run of no time', async () => {
    getHistory.mockResolvedValue({
      ...LIST_RESPONSE,
      items: [item({ thread_id: 't-004', symbols: ['AAPL'], query: '早期的一次研究', status: 'completed', execution_time: 0, created_at: '2026-09-28T12:00:00Z' })],
      total: 1,
    })
    render(<HistoryPage />)

    expect(await screen.findByText(/· 耗时未记录$/)).toBeInTheDocument()
    expect(screen.queryByText(/耗时 0 秒/)).not.toBeInTheDocument()
  })

  it('states the page count beside the page number', async () => {
    getHistory.mockResolvedValue({ ...LIST_RESPONSE, total: 112, has_more: true })
    render(<HistoryPage />)

    expect(await screen.findByText('第 1 / 6 页 · 共 112 条')).toBeInTheDocument()
  })

  it('searches via the search endpoint on submit and returns to the list on clear', async () => {
    searchHistory.mockResolvedValue({
      items: [item({ thread_id: 't-003', symbols: ['MSFT'], query: '微软云业务', status: 'completed', execution_time: 60, created_at: '2026-09-29T09:00:00Z' })],
      keyword: 'MSFT',
      count: 1,
    })

    render(<HistoryPage />)
    await screen.findByText('苹果财报分析')

    fireEvent.change(screen.getByLabelText('搜索历史'), { target: { value: 'MSFT' } })
    fireEvent.click(screen.getByRole('button', { name: '搜索' }))

    expect(await screen.findByText('微软云业务')).toBeInTheDocument()
    expect(searchHistory).toHaveBeenCalledWith('MSFT')
    expect(screen.queryByText('苹果财报分析')).not.toBeInTheDocument()

    // 清除搜索回到全量列表
    fireEvent.click(screen.getByRole('button', { name: '清除' }))
    expect(await screen.findByText('苹果财报分析')).toBeInTheDocument()
    expect(getHistory).toHaveBeenCalledTimes(2)
  })

  it('surfaces the fallback error when the list request rejects', async () => {
    getHistory.mockRejectedValue(new Error('backend down'))

    render(<HistoryPage />)

    expect(await screen.findByText('backend down')).toBeInTheDocument()
    expect(screen.queryByText('暂无分析记录')).toBeNull()
  })

  it('says so in Chinese when the backend cannot be reached, and offers a retry', async () => {
    getHistory.mockRejectedValueOnce(new TypeError('Failed to fetch')).mockResolvedValue({ items: [], total: 0, has_more: false, page: 1 })
    render(<HistoryPage />)

    fireEvent.click(await screen.findByRole('button', { name: '重试' }))
    expect(await screen.findByText('暂无分析记录')).toBeInTheDocument()
    expect(screen.queryByText(/连接不上后端服务/)).toBeNull()
  })

  it('routes react-prefixed records to the ReAct result view', async () => {
    getHistory.mockResolvedValue({
      ...LIST_RESPONSE,
      items: [
        LIST_RESPONSE.items[0],
        item({
          thread_id: 'react-xyz', symbols: ['NVDA'], query: 'Agent 模式分析',
          status: 'completed', execution_time: 45, created_at: '2026-09-28T12:00:00Z',
        }),
      ],
    })

    render(<HistoryPage />)

    const links = await screen.findAllByRole('link', { name: /查看报告/ })
    // Each link names its own record, the visible words first.
    expect(links[0]).toHaveAccessibleName('查看报告：苹果财报分析')
    expect(links).toHaveLength(2)
    // pipeline 记录不带 mode;react- 记录必须带 mode=react(否则 /result 渲染管线视图)
    expect(links[0]).toHaveAttribute('href', '/result?thread_id=t-001')
    expect(links[1]).toHaveAttribute('href', '/result?thread_id=react-xyz&mode=react')
  })

  it('deletes a record after confirm and refreshes list and stats', async () => {
    researchRequest.mockImplementation(async url =>
      url.endsWith('/dependents') ? { watch_items: [{ id: 'w1', symbol: 'AAPL' }], theses: 1, rules: 1, checks: 1 } : { deleted: true }
    )
    // 第一次：完整列表；删除后的刷新：被删记录消失
    getHistory
      .mockResolvedValueOnce(LIST_RESPONSE)
      .mockResolvedValueOnce({ ...LIST_RESPONSE, items: [LIST_RESPONSE.items[1]], total: 1 })

    render(<HistoryPage />)
    await screen.findByText('苹果财报分析')

    fireEvent.click(screen.getByRole('button', { name: '删除记录：苹果财报分析' }))

    expect(await screen.findByText(/关联跟踪：AAPL/)).toBeInTheDocument()

    // The confirmation takes focus when it opens, names itself, and Escape puts focus back.
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect(dialog).toHaveAccessibleName('删除报告及关联记录')
    // The confirmation names the record it will delete.
    expect(screen.getByText('要删除的记录：苹果财报分析')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '连同派生记录一并删除' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '取消' })).toHaveFocus()

    // Tab turns back from the last control to the first instead of leaving the confirmation.
    fireEvent.keyDown(dialog, { key: 'Tab' })
    expect(screen.getByRole('button', { name: '取消' })).toHaveFocus()
    fireEvent.keyDown(dialog, { key: 'Tab', shiftKey: true })
    expect(screen.getByRole('button', { name: '连同派生记录一并删除' })).toHaveFocus()
    fireEvent.keyDown(dialog, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '删除记录：苹果财报分析' })).toHaveFocus()
    // The dialog opens a second time before the delete itself is confirmed.
    fireEvent.click(screen.getByRole('button', { name: '删除记录：苹果财报分析' }))
    expect(await screen.findByText(/关联跟踪：AAPL/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '仅删除报告' }))
    await waitFor(() => expect(researchRequest).toHaveBeenCalledWith('/history/t-001?mode=report_only', undefined, 'DELETE'))
    expect(await screen.findByText('浦发银行基本面')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText('苹果财报分析')).not.toBeInTheDocument())
    // 统计行也随删除刷新(mount 一次 + 删除后一次)
    expect(getHistoryStats).toHaveBeenCalledTimes(2)
  })

  it('keeps the record when the confirm dialog is dismissed', async () => {

    render(<HistoryPage />)
    await screen.findByText('苹果财报分析')

    fireEvent.click(screen.getByRole('button', { name: '删除记录：苹果财报分析' }))

    fireEvent.click(await screen.findByRole('button', { name: '取消' }))
    expect(researchRequest).toHaveBeenCalledTimes(1)
    expect(screen.getByText('苹果财报分析')).toBeInTheDocument()
  })
})

describe('HistoryPage a delete that fails', () => {
  it('states the refusal inside the confirmation, keeps it open, and lets the reader retry', async () => {
    getHistory.mockResolvedValue({
      items: [item({ thread_id: 't-009', symbols: ['AAPL'], query: '苹果财报分析', status: 'completed', execution_time: 5, created_at: '2026-09-28T10:00:00Z' })],
      total: 1,
      page: 1,
      page_size: 10,
      has_more: false,
    })
    researchRequest.mockImplementation(async (url: string) => {
      if (url.endsWith('/dependents')) return { watch_items: [], theses: 0, rules: 0, checks: 0 }
      throw new Error('记录正被跟踪，暂时不能删除')
    })

    render(<HistoryPage />)
    fireEvent.click(await screen.findByRole('button', { name: '删除记录：苹果财报分析' }))
    // Nothing was derived from this record, so the wider choice is not offered.
    expect(await screen.findByText(/没有关联的个人记录/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '连同派生记录一并删除' })).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '仅删除报告' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('记录正被跟踪，暂时不能删除')
    // The confirmation stays open, and its choices can be used again.
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '仅删除报告' })).toBeEnabled()
  })
})

describe('HistoryPage opening a confirmation', () => {
  it('marks the delete button busy until the dependents have been read', async () => {
    getHistory.mockResolvedValue({
      items: [
        item({ thread_id: 't-010', symbols: ['AAPL'], query: '苹果财报分析', status: 'completed', execution_time: 5, created_at: '2026-09-28T10:00:00Z' }),
        item({ thread_id: 't-011', symbols: ['MSFT'], query: '微软云业务', status: 'completed', execution_time: 5, created_at: '2026-09-28T10:00:00Z' }),
      ],
      total: 2,
      page: 1,
      page_size: 10,
      has_more: false,
    })
    let answer: (value: unknown) => void = () => {}
    researchRequest.mockImplementation(
      () => new Promise((resolve) => { answer = resolve }),
    )

    render(<HistoryPage />)
    fireEvent.click(await screen.findByRole('button', { name: '删除记录：苹果财报分析' }))
    // While it reads, no delete button can be pressed again.
    expect(screen.getByRole('button', { name: '删除记录：苹果财报分析' })).toBeDisabled()
    expect(screen.getByRole('button', { name: '删除记录：微软云业务' })).toBeDisabled()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()

    answer({ watch_items: [], theses: 0, rules: 0, checks: 0 })
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
  })
})
