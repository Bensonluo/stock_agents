// @vitest-environment jsdom
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ReviewDetail } from './ReviewDetail'
import { ReviewsIndex } from './ReviewsIndex'
import { reviews } from '@/lib/reviews-api'

const ws = vi.hoisted(() => ({ writable: true }))
vi.mock('@/lib/research-api', () => ({ research: { workspace: vi.fn(async () => ({ mode: 'shared', writable: ws.writable, workspace_id: null })) } }))
vi.mock('@/lib/reviews-api', () => ({ reviews: { detail: vi.fn(), timeline: vi.fn(), monthly: vi.fn(), preferences: vi.fn(), save: vi.fn(), clear: vi.fn() } }))
const base = { status: 'available', reason: null, benchmark: null, window: null, data_quality: 'ok', sample_count: 1 }

describe('review pages', () => {
  it('states an example inside each timeline text field, under its label', async () => {
    vi.mocked(reviews.preferences).mockResolvedValue({ preferences: null, version: 0 })
    vi.mocked(reviews.timeline).mockResolvedValue({ items: [], next_cursor: null })
    vi.mocked(reviews.monthly).mockResolvedValue({ items: [] })
    render(<ReviewsIndex />)
    await waitFor(() => expect(reviews.timeline).toHaveBeenCalled())

    expect(screen.getByLabelText('股票')).toHaveAttribute('placeholder', '如 AAPL、600519')
    expect(screen.getByLabelText('方案')).toHaveAttribute('placeholder', '方案编号')
    expect(screen.getByLabelText('理由')).toHaveAttribute('placeholder', '理由编号')
  })

  beforeEach(() => { vi.resetAllMocks(); window.history.replaceState(null, '', '/') })
  it('shows three independent readings and switches historical versions', async () => {
    vi.mocked(reviews.detail).mockResolvedValue({ check_id: 'c', symbol: 'ABC', readings: { visible_then: { ...base, outcome: 'not_met', value: '0.284', rule_version: 1 }, as_corrected: { ...base, outcome: 'met', value: '0.305', rule_version: 2 } }, dimensions: { direction: { ...base, correct: true }, relative: { ...base, excess_return: '-0.04' }, strategy: { ...base, status: 'not_applicable', reason: 'plan_not_linked' }, execution: { ...base, status: 'not_applicable', reason: 'account_not_linked' } } })
    render(<ReviewDetail checkId="c" />)
    expect(await screen.findByText('方向命中')).toBeTruthy()
    expect(screen.getByText('相对收益：-4.00 个百分点')).toBeTruthy()
    expect(screen.getByText('预期未达')).toBeTruthy()
    expect(screen.getByText(/尚未关联模拟账户/)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('版本读法'), { target: { value: 'as_corrected' } })
    expect(screen.getByText('预期达到')).toBeTruthy()
    expect(screen.getByText('证据值：0.305')).toBeTruthy()
  })
  it('keeps a met business reading visible when direction and benchmark cannot be evaluated', async () => {
    vi.mocked(reviews.detail).mockResolvedValue({ check_id: 'c', symbol: 'ABC', readings: { visible_then: { ...base, outcome: 'met' }, as_corrected: { ...base, outcome: 'met' } }, dimensions: { direction: { ...base, status: 'unavailable', reason: 'pending_maturity' }, relative: { ...base, status: 'unavailable', reason: 'benchmark_not_connected' }, strategy: { ...base, status: 'not_applicable', reason: 'plan_not_linked' }, execution: { ...base, status: 'not_applicable', reason: 'account_not_linked' } } })
    render(<ReviewDetail checkId="c" />)
    expect(await screen.findByText('预期达到')).toBeTruthy()
    expect(screen.getByText(/观察期尚未结束/)).toBeTruthy()
    expect(screen.getByText(/基准尚未接入/)).toBeTruthy()
  })
  it('formats evidence, conditions and calendar windows while retaining raw values', async () => {
    const business = { ...base, value: '0.284', difference: '-0.016', evidence: { metric: 'gross_margin', unit: 'ratio', target_period: '2026Q3' }, rule_version: 1, thesis_version: 2, benchmark: { operator: '>=', threshold: '0.3', unit: 'ratio' }, window: '2026Q3', statement: '成本下降', counter_evidence: ['需求疲弱'] }
    const direction = { ...base, window: { start: '2026-04-01', end: '2026-06-30' } }
    vi.mocked(reviews.detail).mockResolvedValue({ check_id: 'c', symbol: 'ABC', readings: { visible_then: business, as_corrected: business }, dimensions: { direction, relative: base, strategy: base, execution: base } })
    const { container } = render(<ReviewDetail checkId="c" />)
    expect(await screen.findByText('证据值：28.4%')).toBeTruthy()
    expect(screen.getByText('与条件的差：-1.6 个百分点')).toBeTruthy()
    expect(screen.getByText('条件：单季毛利率 不低于 30.0% · 报告期 2026Q3')).toBeTruthy()
    expect(screen.getByText('观察期：2026-04-01 至 2026-06-30（91 天）')).toBeTruthy()
    const businessSection = screen.getByText('经营理由').closest('section')!
    const raw = businessSection.querySelector('details')!
    expect(raw.open).toBe(false)
    expect(raw.textContent).toContain('0.284')
    expect(raw.textContent).toContain('"operator"')
    expect(Array.from(businessSection.querySelectorAll('p')).map(p => p.textContent).join(' ')).not.toContain('0.284')
    expect(Array.from(businessSection.querySelectorAll('p')).map(p => p.textContent).join(' ')).not.toContain('{"operator"')
    expect(container.querySelectorAll('details')).toHaveLength(2)
  })
  it('reads a condition object without exposing its JSON in the summary', async () => {
    const business = { ...base, rule_version: { metric: 'gross_margin', operator: '>=', threshold: '0.3', unit: 'ratio', target_period: '2026Q3' }, thesis_version: 2 }
    vi.mocked(reviews.detail).mockResolvedValue({ check_id: 'c', symbol: 'ABC', readings: { visible_then: business, as_corrected: business }, dimensions: { direction: base, relative: base, strategy: base, execution: base } })
    render(<ReviewDetail checkId="c" />)
    expect(await screen.findByText('条件：单季毛利率 不低于 30.0% · 报告期 2026Q3')).toBeTruthy()
    const section = screen.getByText('经营理由').closest('section')!
    expect(section.querySelector('details')?.textContent).toContain('"metric"')
    expect(Array.from(section.querySelectorAll('p')).map(p => p.textContent).join(' ')).not.toContain('"metric"')
  })
  it('omits missing observation windows and conditions without adding raw blocks', async () => {
    vi.mocked(reviews.detail).mockResolvedValue({ check_id: 'c', symbol: 'ABC', readings: { visible_then: base, as_corrected: base }, dimensions: { direction: base, relative: base, strategy: base, execution: base } })
    const { container } = render(<ReviewDetail checkId="c" />)
    await screen.findByText('经营理由')
    expect(screen.queryByText(/^观察期：/)).toBeNull()
    expect(screen.queryByText(/^条件：/)).toBeNull()
    expect(container.querySelector('details')).toBeNull()
  })
  it('keeps filters in the URL and saves and clears confirmed preferences', async () => {
    vi.mocked(reviews.timeline).mockResolvedValue({ items: [], next_cursor: null })
    vi.mocked(reviews.monthly).mockResolvedValue({ items: [] })
    vi.mocked(reviews.preferences).mockResolvedValue({ preferences: null, version: 0 })
    vi.mocked(reviews.save).mockResolvedValue({ preferences: { horizons: [], metrics: ['毛利率'], topics: [] }, version: 1 })
    vi.mocked(reviews.clear).mockResolvedValue({ preferences: null, version: 2 })
    render(<ReviewsIndex />)
    await waitFor(() => expect(reviews.preferences).toHaveBeenCalled())
    fireEvent.change(screen.getByLabelText('股票'), { target: { value: 'ABC' } })
    // The typed filter reaches the address once the typing pauses.
    await waitFor(() => expect(window.location.search).toContain('symbol=ABC'))
    fireEvent.change(screen.getByLabelText('指标（逗号或顿号分隔）'), { target: { value: '毛利率' } })
    expect(screen.getByText('将保存为 1 项：毛利率')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('指标（逗号或顿号分隔）'), { target: { value: '毛利率，ROE、负债率' } })
    expect(screen.getByText('将保存为 3 项：毛利率 · ROE · 负债率')).toBeInTheDocument()
    fireEvent.click(screen.getByText('保存偏好'))
    await waitFor(() => expect(reviews.save).toHaveBeenCalledWith({ horizons: [], metrics: ['毛利率', 'ROE', '负债率'], topics: [] }, 0))
    expect(await screen.findByRole('status')).toHaveTextContent('偏好已保存')
    const native = vi.spyOn(window, 'confirm').mockReturnValue(true)
    fireEvent.click(screen.getAllByText('清除偏好')[0])
    expect(reviews.clear).not.toHaveBeenCalled()
    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveTextContent('清除已保存的 1 项研究偏好？清除后需要重新填写。')
    fireEvent.click(within(dialog).getByRole('button', { name: '清除偏好' }))
    await waitFor(() => expect(reviews.clear).toHaveBeenCalledWith(1))
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('已清除偏好'))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(native).not.toHaveBeenCalled()
    native.mockRestore()
  })
  it('keeps saved preferences when the reader declines the clearing', async () => {
    vi.mocked(reviews.timeline).mockResolvedValue({ items: [], next_cursor: null })
    vi.mocked(reviews.monthly).mockResolvedValue({ items: [] })
    vi.mocked(reviews.preferences).mockResolvedValue({
      preferences: { horizons: ['1 个季度'], metrics: ['毛利率', 'ROE'], topics: [] },
      version: 1,
    })
    vi.mocked(reviews.clear).mockClear()
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    render(<ReviewsIndex />)
    await waitFor(() => expect(reviews.preferences).toHaveBeenCalled())
    fireEvent.click(screen.getByText('清除偏好'))
    expect(reviews.clear).not.toHaveBeenCalled()
    const dialog = await screen.findByRole('dialog')
    fireEvent.click(within(dialog).getByRole('button', { name: '取消' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(reviews.clear).not.toHaveBeenCalled()
    expect(screen.getByLabelText('指标（逗号或顿号分隔）')).toHaveProperty('value', '毛利率, ROE')
    confirm.mockRestore()
  })
  it('asks in its own words before an unsaved draft is emptied', async () => {
    vi.mocked(reviews.timeline).mockResolvedValue({ items: [], next_cursor: null })
    vi.mocked(reviews.monthly).mockResolvedValue({ items: [] })
    vi.mocked(reviews.preferences).mockResolvedValue({ preferences: null, version: 0 })
    vi.mocked(reviews.clear).mockResolvedValue({ preferences: null, version: 1 })
    render(<ReviewsIndex />)
    await waitFor(() => expect(reviews.preferences).toHaveBeenCalled())
    const field = screen.getByLabelText('指标（逗号或顿号分隔）')
    fireEvent.change(field, { target: { value: '毛利率, ROE' } })
    fireEvent.click(screen.getByRole('button', { name: '清除偏好' }))
    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveTextContent('清空尚未保存的 2 项？')
    expect(reviews.clear).not.toHaveBeenCalled()
    fireEvent.click(within(dialog).getByRole('button', { name: '清空未保存的内容' }))
    await waitFor(() => expect(field).toHaveProperty('value', ''))
    expect(reviews.clear).toHaveBeenCalledWith(0)
    expect(screen.queryByRole('dialog')).toBeNull()
  })
  it('distinguishes loading, failed and empty timeline and monthly results', async () => {
    let rejectTimeline!: (error: Error) => void
    let rejectMonthly!: (error: Error) => void
    vi.mocked(reviews.preferences).mockResolvedValue({ preferences: null, version: 0 })
    vi.mocked(reviews.timeline).mockReturnValueOnce(new Promise((_, reject) => { rejectTimeline = reject }))
      .mockResolvedValue({ items: [], next_cursor: null })
    vi.mocked(reviews.monthly).mockReturnValueOnce(new Promise((_, reject) => { rejectMonthly = reject }))
      .mockResolvedValue({ items: [] })
    render(<ReviewsIndex />)
    await waitFor(() => expect(reviews.timeline).toHaveBeenCalled())
    expect(screen.getByText('正在加载时间线…')).toBeTruthy()
    expect(screen.getByText('正在加载月度摘要…')).toBeTruthy()
    expect(screen.queryByText('没有符合条件的变化记录。')).toBeNull()
    await act(async () => { rejectTimeline(new Error('offline')); rejectMonthly(new Error('offline')) })
    expect(await screen.findByText('加载时间线失败')).toBeTruthy()
    expect(screen.getByText('加载月度摘要失败')).toBeTruthy()
    expect(screen.queryByText('没有符合条件的变化记录。')).toBeNull()
    expect(screen.queryByText('这个月还没有摘要条目。')).toBeNull()
    fireEvent.change(screen.getByLabelText('股票'), { target: { value: 'ABC' } })
    expect(await screen.findByText('没有符合条件的变化记录。')).toBeTruthy()
    expect(screen.getByText('当前的条件把记录都筛掉了。')).toBeTruthy()
    expect(screen.getByText('加载月度摘要失败')).toBeTruthy()
  })
  it('states an empty timeline in a read-only workspace as a shelf nothing can reach', async () => {
    ws.writable = false
    try {
      vi.mocked(reviews.timeline).mockResolvedValue({ items: [], next_cursor: null })
      vi.mocked(reviews.monthly).mockResolvedValue({ items: [] })
      vi.mocked(reviews.preferences).mockResolvedValue({ preferences: null, version: 0 })
      render(<ReviewsIndex />)
      expect(await screen.findByText('当前环境不保存个人记录，这里不会出现变化记录。')).toBeTruthy()
      expect(screen.queryByText('还没有变化记录。')).toBeNull()
    } finally { ws.writable = true }
  })
  it('asks the timeline once for a typed filter, after the typing pauses', async () => {
    vi.mocked(reviews.timeline).mockResolvedValue({ items: [], next_cursor: null })
    vi.mocked(reviews.monthly).mockResolvedValue({ items: [] })
    vi.mocked(reviews.preferences).mockResolvedValue({ preferences: null, version: 0 })
    render(<ReviewsIndex />)
    await waitFor(() => expect(reviews.timeline).toHaveBeenCalledTimes(1))
    const box = screen.getByLabelText('方案')
    for (const value of ['p', 'pl', 'pla', 'plan']) fireEvent.change(box, { target: { value } })
    expect(reviews.timeline).toHaveBeenCalledTimes(1)
    expect(box).toHaveValue('plan')
    expect(await screen.findByText('当前的条件把记录都筛掉了。')).toBeTruthy()
    expect(reviews.timeline).toHaveBeenCalledTimes(2)
    expect(vi.mocked(reviews.timeline).mock.calls[1][0]?.get('plan_id')).toBe('plan')
  })
  it('retries a failed timeline and monthly summary with the same filters', async () => {
    vi.mocked(reviews.preferences).mockResolvedValue({ preferences: null, version: 0 })
    vi.mocked(reviews.timeline).mockRejectedValueOnce(new Error('offline')).mockResolvedValue({ items: [], next_cursor: null })
    vi.mocked(reviews.monthly).mockRejectedValueOnce(new Error('offline')).mockResolvedValue({ items: [] })
    render(<ReviewsIndex />)
    expect(await screen.findByText('加载时间线失败')).toBeTruthy()
    expect(screen.getByText('加载月度摘要失败')).toBeTruthy()
    expect(reviews.timeline).toHaveBeenCalledTimes(1)
    fireEvent.click(within(screen.getByText('加载时间线失败').closest('[role=alert]') as HTMLElement).getByRole('button', { name: '重试' }))
    expect(await screen.findByText('还没有变化记录。')).toBeTruthy()
    expect(screen.getByText('这个月还没有摘要条目。')).toBeTruthy()
    expect(reviews.timeline).toHaveBeenCalledTimes(2)
    expect(screen.queryByText('加载月度摘要失败')).toBeNull()
  })
  it('retries failed preferences without losing the filters in the address', async () => {
    vi.mocked(reviews.preferences).mockRejectedValueOnce(new TypeError('Failed to fetch')).mockResolvedValue({ preferences: { horizons: ['下季度'], metrics: [], topics: [] }, version: 1 })
    vi.mocked(reviews.timeline).mockResolvedValue({ items: [], next_cursor: null })
    vi.mocked(reviews.monthly).mockResolvedValue({ items: [] })
    window.history.replaceState(null, '', '/reviews?symbol=ABC')
    render(<ReviewsIndex />)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('重试')
    fireEvent.click(within(alert).getByRole('button', { name: '重试' }))
    expect(await screen.findByDisplayValue('下季度')).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
  })
  it('ignores older responses after filters or month change', async () => {
    let resolveTimeline!: (value: Awaited<ReturnType<typeof reviews.timeline>>) => void
    let resolveMonthly!: (value: Awaited<ReturnType<typeof reviews.monthly>>) => void
    vi.mocked(reviews.preferences).mockResolvedValue({ preferences: null, version: 0 })
    vi.mocked(reviews.timeline).mockReturnValueOnce(new Promise(resolve => { resolveTimeline = resolve }))
      .mockResolvedValue({ items: [{ id: 'new', kind: 'check', at: '2026-01-01', symbol: 'NEW', summary: '新结果', href: '/' }], next_cursor: null })
    vi.mocked(reviews.monthly).mockReturnValueOnce(new Promise(resolve => { resolveMonthly = resolve }))
      .mockResolvedValue({ items: [{ symbol: 'NEW', statement: '新月份', at: '2026-01-01', counter_evidence: [], sample_scope: { watch_items: 1 }, href: '/' }] })
    render(<ReviewsIndex />)
    await waitFor(() => expect(reviews.timeline).toHaveBeenCalled())
    fireEvent.change(screen.getByLabelText('股票'), { target: { value: 'NEW' } })
    // The monthly summary's month list; the two range dates read their month under their own group.
    fireEvent.change(within(screen.getByRole('group', { name: '月份' })).getByLabelText('月'), { target: { value: '01' } })
    expect(await screen.findByText(/新结果/)).toBeTruthy()
    expect(await screen.findByText(/新月份/)).toBeTruthy()
    await act(async () => {
      resolveTimeline({ items: [], next_cursor: null })
      resolveMonthly({ items: [] })
    })
    expect(screen.getByText(/新结果/)).toBeTruthy()
    expect(screen.getByText(/新月份/)).toBeTruthy()
  })
})

  it('reads the timeline dates in the page’s words and sends the range it states', async () => {
    vi.mocked(reviews.timeline).mockResolvedValue({ items: [], next_cursor: null } as never)
    vi.mocked(reviews.monthly).mockResolvedValue({ items: [] } as never)
    vi.mocked(reviews.preferences).mockResolvedValue({ preferences: null, version: 0 } as never)
    render(<ReviewsIndex />)
    const from = within(await screen.findByRole('group', { name: '起始日期' }))
    expect(from.getByLabelText('年')).toHaveValue('')
    fireEvent.change(from.getByLabelText('年'), { target: { value: '2026' } })
    fireEvent.change(from.getByLabelText('月'), { target: { value: '10' } })
    fireEvent.change(from.getByLabelText('日'), { target: { value: '08' } })
    await waitFor(() => expect(vi.mocked(reviews.timeline).mock.lastCall?.[0].get('from')).toBe('2026-10-08'))
  })


describe('a read-only workspace', () => {
  it('keeps the saved preferences readable and takes the form away', async () => {
    ws.writable = false
    try {
      vi.mocked(reviews.preferences).mockResolvedValue({ version: 3, preferences: { horizons: ['一年'], metrics: ['毛利率'], topics: [] } })
      const view = render(<ReviewsIndex />)
      expect(await screen.findByText('当前环境不保存个人记录：复盘偏好不能保存，已有的研究报告不受影响。')).toBeInTheDocument()
      expect(await screen.findByText('一年')).toBeInTheDocument()
      expect(screen.getByText('未填写')).toBeInTheDocument()
      expect(screen.queryByLabelText(/研究期限/)).toBeNull()
      expect(screen.queryByText('保存偏好')).toBeNull()
      view.unmount()
    } finally { ws.writable = true }
  })
})

