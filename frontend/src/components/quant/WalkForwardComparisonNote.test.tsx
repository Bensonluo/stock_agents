// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { WalkForwardComparisonNote } from './WalkForwardComparisonNote'

afterEach(cleanup)
describe('walk-forward comparison disclosure', () => {
  it('explains the tested dates and transition-cost limitation', () => {
    render(<WalkForwardComparisonNote status="available" />)
    const note = screen.getByRole('note', { name: '样本外比较范围' })
    expect(note).toHaveTextContent('隔离和禁运期间不计收益')
    expect(note).toHaveTextContent('没有计入策略之间切换持仓的额外成本')
    expect(note).toHaveTextContent('包含各折首日收益')
    expect(note).toHaveTextContent('每折从空仓开始')
    expect(note).toHaveTextContent('缺少开盘价时不假定已持仓')
    expect(note).toHaveTextContent('即使不是例行调仓日')
    expect(note).toHaveTextContent('有效开盘价仅作为可能成交的代理')
    expect(note).toHaveTextContent('缺前收时拒单')
    expect(note).toHaveTextContent('不是订单实际成交后的持仓')
  })

  it('states the calendar and missing dates, folds and omitted count', () => {
    render(<WalkForwardComparisonNote status="incomplete_prices" coverage={{
      calendar_basis: 'exchange_calendar', calendar_provider: 'exchange_calendars',
      calendar_version: '4.13.4', calendar_complete: true, test_days: 12, compared_days: 11,
      missing: [{ date: '2024-01-04', reason: 'missing_previous_close', previous_session: '2024-01-03' }],
      missing_omitted: 2, folds_affected: [1, 3],
    }} />)
    const note = screen.getByRole('note')
    expect(note).toHaveTextContent('交易日历（exchange_calendars 4.13.4）')
    expect(note).toHaveTextContent('2024-01-04：缺少前一交易日收盘价')
    expect(note).toHaveTextContent('前一交易日 2024-01-03')
    expect(note).toHaveTextContent('受影响的折：1、3')
    expect(note).toHaveTextContent('另有 2 条未列出')
  })

  it('names the exchange whose calendar an A-share benchmark was read on', () => {
    render(<WalkForwardComparisonNote status="incomplete_prices" coverage={{
      calendar_basis: 'exchange_calendar', calendar_exchange: 'XSHG', calendar_provider: 'exchange_calendars',
      calendar_version: '4.13.4', calendar_complete: true, test_days: 12, compared_days: 11,
      missing: [], missing_omitted: 0, folds_affected: [],
    }} />)
    expect(screen.getByRole('note')).toHaveTextContent('交易日历（上交所 · exchange_calendars 4.13.4）')
  })

  it('distinguishes an absent benchmark from missing aligned prices', () => {
    const { rerender } = render(<WalkForwardComparisonNote status="not_provided" />)
    expect(screen.getByRole('note')).toHaveTextContent('未提供基准或基准数据未加载')
    rerender(<WalkForwardComparisonNote status="incomplete_prices" />)
    expect(screen.getByRole('note')).toHaveTextContent('前一交易日收盘价缺失或无效')
    expect(screen.getByRole('note')).not.toHaveTextContent('未提供基准或基准数据未加载')
    rerender(<WalkForwardComparisonNote status="no_test_periods" />)
    expect(screen.getByRole('note')).toHaveTextContent('没有可用于比较的样本外检验区间')
  })
})
