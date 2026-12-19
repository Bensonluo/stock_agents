// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { TradeListTable } from './TradeListTable'

describe('TradeListTable', () => {
  it('lists each round trip on a row', () => {
    render(
      <TradeListTable
        trades={[
          { action: 'buy', date: '2024-07-26 00:00:00', price: 79.11, cost: 1 },
          { action: 'sell', date: '2025-07-11 00:00:00', price: 130.63, cost: 1, pnl: 6488.94 },
        ]}
      />,
    )
    const table = screen.getByRole('table', { name: 'Trades' })
    expect(table.querySelector('tbody')?.textContent).toBe(
      '2024-07-262025-07-1179.11130.63—+6,488.94————',
    )
  })

  it('lists the size and the return of a round trip, and marks a closing liquidation', () => {
    render(
      <TradeListTable
        trades={[
          { action: 'buy', date: '2024-07-26 00:00:00', price: 79.11, shares: 126.05 },
          {
            action: 'sell',
            date: '2025-07-11 00:00:00',
            price: 130.63,
            shares: 126.05,
            pnl: 6488.94,
            return_pct: 65.0,
            bars_held: 241,
            run_up_pct: 72.5,
            drawdown_pct: -8.25,
            liquidated_at_end: true,
          },
        ]}
      />,
    )
    const table = screen.getByRole('table', { name: 'Trades' })
    expect(Array.from(table.querySelectorAll('th')).map((th) => th.textContent)).toEqual([
      '入场日',
      '出场日',
      '入场价',
      '出场价',
      '股数',
      '盈亏',
      '收益率',
      '持有 bar 数',
      '最大浮盈',
      '最大浮亏',
    ])
    expect(table.querySelector('tbody')?.textContent).toBe(
      '2024-07-262025-07-11 · 期末强平79.11130.63126.05+6,488.94+65.00%241+72.50%-8.25%',
    )
  })

  it("states what a round trip's profit figure has had taken out", () => {
    render(
      <TradeListTable
        trades={[
          { action: 'buy', date: '2024-07-26', price: 79.11, cost: 1 },
          { action: 'sell', date: '2025-07-11', price: 130.63, cost: 1, pnl: 6488.94 },
        ]}
      />,
    )
    const caption = screen.getByRole('table', { name: 'Trades' }).querySelector('caption')
    expect(caption?.textContent).toContain('盈亏已扣除买卖两侧的成交费用')
    expect(caption?.textContent).toContain('未扣费用')
  })

  it('renders nothing without a trade', () => {
    const { container } = render(<TradeListTable trades={[]} />)
    expect(container).toBeEmptyDOMElement()
  })
})
