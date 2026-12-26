// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor, cleanup } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { WatchThesisDialog } from './WatchThesisDialog'
import { WatchlistView } from './WatchlistView'
import { TrackingDetail } from './TrackingDetail'

const response = (data: unknown) => ({ ok: true, json: async () => data })
const workspace = { mode: 'single', writable: true, workspace_id: 'local' }
const prefill = { statement: '提价抵消成本', counter_evidence: ['成本上涨'], conditions: [{ key: 'margin', label: '毛利率', kind: 'metric', metric: 'gross_margin', operator: '>=', threshold: '0.30', target_period: '2026Q3', unit: 'ratio', basis: 'consolidated', availability: 'available' }], source: { thread_id: 'react-1', action: null, observed_at: null, formula_version: null } }
const detail = { watch_item: { id: 'w1', market: 'CN', symbol: '600000', status: 'active' }, thesis: { id: 't1', version: 1, statement: '提价抵消成本', counter_evidence: [] }, rule: { id: 'r1', version: 1, metric: 'gross_margin', kind: 'metric', operator: '>=', threshold: '0.30', target_period: '2026Q3' }, theses: [{ id: 't1', version: 1, statement: '提价抵消成本' }], checks: [{ id: 'c1', outcome: 'not_met', evidence: { value: '0.284', disclosed_at: '2026-10-01', obtained_at: '2026-10-02', revision: '1' }, difference: '-0.016', reason: null }], reviews: [], reports: [] }
afterEach(() => { cleanup(); vi.unstubAllGlobals() })
describe('tracking journeys with synthetic responses', () => {
  it('shows prefill, condition details and posts the confirmed rule', async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(response(prefill)).mockResolvedValueOnce(response({}))
    vi.stubGlobal('fetch', fetcher)
    render(<WatchThesisDialog symbol="600000" threadId="react-1" onClose={() => {}} />)
    expect(await screen.findByDisplayValue('提价抵消成本')).toBeInTheDocument()
    expect(screen.getByText('成本上涨')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('观察条件'), { target: { value: 'margin' } })
    expect(screen.getByText('报告期：2026Q3')).toBeInTheDocument()
    expect(screen.getByText('单位：ratio')).toBeInTheDocument()
    expect(screen.getByText('比较方式：>=')).toBeInTheDocument()
    expect(screen.getByText('数据可用性：可用')).toBeInTheDocument()
    fireEvent.click(screen.getByText('确认关注'))
    await screen.findByText(/已保存/)
    expect(JSON.parse(fetcher.mock.calls[1][1].body)).toMatchObject({ symbol: '600000', source_thread_id: 'react-1', rule: { kind: 'metric', threshold: '0.30', target_period: '2026Q3' } })
  })
  it('posts a manual condition without inventing a metric', async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(response(prefill)).mockResolvedValueOnce(response({}))
    vi.stubGlobal('fetch', fetcher)
    render(<WatchThesisDialog symbol="600000" threadId="react-1" onClose={() => {}} />)
    await screen.findByDisplayValue('提价抵消成本')
    fireEvent.change(screen.getByLabelText('观察条件'), { target: { value: 'manual' } })
    fireEvent.change(screen.getByLabelText('人工检查内容'), { target: { value: '核对执行力' } })
    fireEvent.click(screen.getByText('确认关注'))
    await screen.findByText(/已保存/)
    expect(JSON.parse(fetcher.mock.calls[1][1].body).rule).toEqual({ kind: 'manual', note: '核对执行力', due_at: null })
  })
  it('hides personal content in shared mode', async () => {
    const fetcher = vi.fn().mockResolvedValue(response({ mode: 'shared', writable: false, workspace_id: null }))
    vi.stubGlobal('fetch', fetcher)
    render(<WatchlistView />)
    expect(await screen.findByText(/当前环境不保存个人记录/)).toBeInTheDocument()
    expect(screen.queryByText('创建档案')).not.toBeInTheDocument()
    expect(fetcher).toHaveBeenCalledTimes(1)
  })

  it('explains a read-only watchlist and points to the reports that exist', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ mode: 'shared', writable: false, workspace_id: null })))
    render(<WatchlistView />)
    expect(await screen.findByText('还没有跟踪。')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '查看历史记录' })).toHaveAttribute('href', '/history')
  })
  it('creates a blank archive and confines a wide list to a scroll region', async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(response(workspace)).mockResolvedValueOnce(response({ items: [] })).mockResolvedValueOnce(response({})).mockResolvedValueOnce(response({ items: [{ id: 'w1', symbol: '600000', market: 'CN', status: 'active' }] }))
    vi.stubGlobal('fetch', fetcher)
    render(<WatchlistView />)
    fireEvent.change(await screen.findByLabelText(/代码/), { target: { value: '600000' } })
    fireEvent.click(screen.getByText('创建档案'))
    expect(await screen.findByRole('link', { name: '600000' })).toBeInTheDocument()
    expect(screen.getByRole('table').parentElement).toHaveClass('overflow-x-auto')
    expect(JSON.parse(fetcher.mock.calls[2][1].body)).toMatchObject({ market: 'CN', symbol: '600000', rule: null })
    expect(screen.getByText(/如需设置观察条件，请从个股研究报告中创建跟踪/)).toBeInTheDocument()
  })
  it('distinguishes a loading or failed watchlist request from an empty list', async () => {
    let fail!: (error: Error) => void
    const pending = new Promise((_, reject) => { fail = reject })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(response(workspace)).mockReturnValueOnce(pending).mockResolvedValueOnce(response({ items: [] })))
    render(<WatchlistView />)
    expect(await screen.findByText('正在加载跟踪记录…')).toBeInTheDocument()
    expect(screen.queryByText(/暂无跟踪记录/)).not.toBeInTheDocument()
    fail(new Error('network error'))
    expect(await screen.findByRole('alert')).toHaveTextContent('无法读取关注列表')
    expect(screen.queryByText(/暂无跟踪记录/)).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '重试' }))
    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
  })
  it('retries an unreadable workspace and then reads the list', async () => {
    const fetcher = vi.fn().mockRejectedValueOnce(new TypeError('Failed to fetch')).mockResolvedValueOnce(response(workspace)).mockResolvedValueOnce(response({ items: [] }))
    vi.stubGlobal('fetch', fetcher)
    render(<WatchlistView />)
    expect(await screen.findByRole('alert')).toHaveTextContent('无法读取工作区状态')
    fireEvent.click(screen.getByRole('button', { name: '重试' }))
    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(3))
  })
  it('shows evidence and requires a reason before completing a review', async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(response(workspace)).mockResolvedValueOnce(response(detail))
    vi.stubGlobal('fetch', fetcher)
    render(<TrackingDetail id="w1" />)
    expect(await screen.findByText('数值：28.4%')).toBeInTheDocument()
    expect(screen.getByText('相对基准：-1.6 个百分点')).toBeInTheDocument()
    expect(screen.getByText('还需核对单位售价、单位成本和产品结构')).toBeInTheDocument()
    fireEvent.click(screen.getByText('维持'))
    expect(screen.getByRole('alert')).toHaveTextContent('请填写原因')
    expect(fetcher).toHaveBeenCalledTimes(2)
  })
  it('closes the archive confirmation after a successful archive', async () => {
    const archived = { ...detail, watch_item: { ...detail.watch_item, status: 'archived' } }
    const fetcher = vi.fn().mockResolvedValueOnce(response(workspace)).mockResolvedValueOnce(response(detail)).mockResolvedValueOnce(response({})).mockResolvedValueOnce(response(archived))
    vi.stubGlobal('fetch', fetcher)
    render(<TrackingDetail id="w1" />)
    fireEvent.click(await screen.findByRole('button', { name: '归档' }))
    fireEvent.click(screen.getByRole('button', { name: '确认归档' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: '确认归档' })).not.toBeInTheDocument())
    expect(screen.queryByRole('button', { name: '归档' })).not.toBeInTheDocument()
    expect(fetcher).toHaveBeenCalledTimes(4)
  })
  it('keeps archive confirmation available when the request fails', async () => {
    const failure = { ok: false, status: 500, clone: () => ({ json: async () => ({ detail: '归档失败' }) }) }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(response(workspace)).mockResolvedValueOnce(response(detail)).mockResolvedValueOnce(failure))
    render(<TrackingDetail id="w1" />)
    fireEvent.click(await screen.findByRole('button', { name: '归档' }))
    fireEvent.click(screen.getByRole('button', { name: '确认归档' }))
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '确认归档' })).toBeEnabled()
  })
  it('does not offer another archive if the successful write is followed by a failed refresh', async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(response(workspace)).mockResolvedValueOnce(response(detail)).mockResolvedValueOnce(response({})).mockRejectedValueOnce(new Error('network error'))
    vi.stubGlobal('fetch', fetcher)
    render(<TrackingDetail id="w1" />)
    fireEvent.click(await screen.findByRole('button', { name: '归档' }))
    fireEvent.click(screen.getByRole('button', { name: '确认归档' }))
    expect(await screen.findByText('无法读取跟踪详情')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '确认归档' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '归档' })).not.toBeInTheDocument()
  })
  it.each(['维持', '结束', '确认修订'])('requires a reason for %s', async action => {
    const fetcher = vi.fn().mockResolvedValueOnce(response(workspace)).mockResolvedValueOnce(response(detail))
    vi.stubGlobal('fetch', fetcher)
    render(<TrackingDetail id="w1" />)
    await screen.findByText('数值：28.4%')
    if (action === '确认修订') fireEvent.click(screen.getByText('修订'))
    fireEvent.click(screen.getByText(action))
    expect(screen.getByRole('alert')).toHaveTextContent('请填写原因')
    expect(fetcher).toHaveBeenCalledTimes(2)
  })
  it.each([['met', '达到预期'], ['insufficient_data', '数据不足'], ['waiting_disclosure', '等待披露']])('shows %s without a review action', async (outcome, label) => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(response(workspace)).mockResolvedValueOnce(response({ ...detail, checks: [{ ...detail.checks[0], outcome, evidence: outcome === 'met' ? detail.checks[0].evidence : null }] })))
    render(<TrackingDetail id="w1" />)
    expect(await screen.findByText(`结果：${label}`)).toBeInTheDocument()
    expect(screen.queryByText('维持')).not.toBeInTheDocument()
  })
  it('hides a snoozed review until its effective time', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(response(workspace)).mockResolvedValueOnce(response({ ...detail, reviews: [{ id: 'v1', check_id: 'c1', action: 'snooze', effective_at: '2099-01-01T00:00:00Z' }] })))
    render(<TrackingDetail id="w1" />)
    expect(await screen.findByText(/已稍后再看/)).toBeInTheDocument()
    expect(screen.queryByText('维持')).not.toBeInTheDocument()
  })
  it('keeps the entered threshold when a stale review returns the latest version', async () => {
    const stale = { detail: { code: 'stale_version', latest: { thesis: { version: 2 }, rule: { threshold: '0.31' } } } }
    const failure = { ok: false, status: 409, clone: () => ({ json: async () => stale }) }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(response(workspace)).mockResolvedValueOnce(response(detail)).mockResolvedValueOnce(failure))
    render(<TrackingDetail id="w1" />)
    fireEvent.change(await screen.findByLabelText('原因或查证笔记'), { target: { value: '需要复核' } })
    fireEvent.click(screen.getByText('维持'))
    expect(await screen.findByText(/版本冲突，请比较/)).toBeInTheDocument()
    expect(screen.getByText(/您的基准值：0.30/)).toBeInTheDocument()
    expect(screen.getByText(/0.31/)).toBeInTheDocument()
  })
  it('compares another period only when checks share the same rule', async () => {
    const current = { ...detail.checks[0], rule_version_id: 'r1', target_period: '2026Q3', checked_at: '2026-10-02' }
    const prior = { ...detail.checks[0], id: 'c0', rule_version_id: 'r1', target_period: '2026Q2', checked_at: '2026-07-01', evidence: { ...detail.checks[0].evidence, value: '0.321' } }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(response(workspace)).mockResolvedValueOnce(response({ ...detail, checks: [current, prior] })))
    render(<TrackingDetail id="w1" />)
    expect(await screen.findByText('相对上期：-3.7 个百分点')).toBeInTheDocument()
  })
  it('trials a threshold without writing a review', async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(response(workspace)).mockResolvedValueOnce(response(detail)).mockResolvedValueOnce(response({ trial: { outcome: 'met', value: '0.284', difference: '0.004' } }))
    vi.stubGlobal('fetch', fetcher)
    render(<TrackingDetail id="w1" />)
    fireEvent.change(await screen.findByLabelText('试算基准值'), { target: { value: '0.28' } })
    fireEvent.click(screen.getByText('试算'))
    await waitFor(() => expect(screen.getByText(/达到预期 · 值/)).toBeInTheDocument())
    expect(fetcher.mock.calls[2][0]).toContain('/trial')
    expect(fetcher).toHaveBeenCalledTimes(3)
  })
})
