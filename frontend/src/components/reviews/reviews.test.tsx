// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ReviewDetail } from './ReviewDetail'
import { ReviewsIndex } from './ReviewsIndex'
import { reviews } from '@/lib/reviews-api'

vi.mock('@/lib/reviews-api', () => ({ reviews: { detail: vi.fn(), timeline: vi.fn(), monthly: vi.fn(), preferences: vi.fn(), save: vi.fn(), clear: vi.fn() } }))
const base = { status: 'available', reason: null, benchmark: null, window: null, data_quality: 'ok', sample_count: 1 }

describe('review pages', () => {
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
    expect(window.location.search).toContain('symbol=ABC')
    fireEvent.change(screen.getByLabelText('指标（逗号分隔）'), { target: { value: '毛利率' } })
    fireEvent.click(screen.getByText('保存偏好'))
    await waitFor(() => expect(reviews.save).toHaveBeenCalledWith({ horizons: [], metrics: ['毛利率'], topics: [] }, 0))
    fireEvent.click(screen.getByText('清除偏好'))
    await waitFor(() => expect(reviews.clear).toHaveBeenCalledWith(1))
  })
})
