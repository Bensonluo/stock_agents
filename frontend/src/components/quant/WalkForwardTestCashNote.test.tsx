// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { WalkForwardFold } from '@/lib/quant-api'
import { metricsCsv } from '@/lib/metric-csv'
import { testCashNotes, WalkForwardTestCashNote } from './WalkForwardTestCashNote'

const fold: WalkForwardFold = {
  fold: 0, train_start: '', train_end: '', test_start: '', test_end: '', purge_bars: 0,
  selected_candidate: 'x', train_sharpe: 1, test_sharpe: 1, test_return: 0,
  test_cash: {
    rebalances: 2, book_cash_rebalances: 1, counts: { missing_data: 1, active_cash: 1, untradable: 0, unknown: 0 },
    first_missing_data: { date: '2026-01-01', sleeve: 'x', reason: 'missing_fundamentals' },
    first_active_cash: { date: '2026-01-02', sleeve: 'x', reason: 'negative_absolute_momentum' },
    first_untradable: null, first_unknown: null, blocked_orders: { count: 1, by_reason: { limit_up: 1 }, first: { date: '2026-01-03', symbol: 'A,B', reason: 'limit_up' } }, rows: [], rows_omitted: 0,
  },
}

describe('test-window cash reading', () => {
  it('states each kind and the first blocked order in Chinese', () => {
    render(<WalkForwardTestCashNote folds={[fold]} />)
    expect(screen.getByRole('note', { name: '测试期空仓原因' }).textContent).toContain('缺少基本面数据')
    expect(screen.getByText(/主动空仓 1 次/).textContent).toContain('涨停')
    expect(screen.getByText(/主动空仓 1 次/).textContent).toContain('全组合空仓 1 次')
  })
  it('does not render for an older result', () => {
    const { container } = render(<WalkForwardTestCashNote folds={[{ ...fold, test_cash: undefined }]} />)
    expect(container.firstChild).toBeNull()
  })
  it('exports the same fold reading with CSV quoting', () => {
    const csv = metricsCsv([], testCashNotes([fold]))
    expect(csv).toContain('测试期空仓原因,第 1 折,"')
    expect(csv).toContain('A,B')
    expect(csv).toContain('调仓 2 次；全组合空仓 1 次')
  })
})
