// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { TradeStatsTable } from './TradeStatsTable'

afterEach(cleanup)

describe('TradeStatsTable', () => {
  it('renders nothing when the result states no trade stats', () => {
    const { container } = render(<TradeStatsTable stats={null} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('states the trade distribution and what the amounts include', () => {
    render(
      <TradeStatsTable
        stats={{
          won_trades: 2,
          lost_trades: 1,
          profit_factor: 3.5,
          avg_trade: 12.5,
          avg_win: 27.5,
          avg_loss: -30,
          payoff_ratio: 0.916667,
          largest_win: 30,
          largest_loss: -30,
          avg_bars_held: 4.4,
          time_in_market: 0.62,
          sqn: 2.6,
          sqn_trades: 30,
          max_win_streak: 4,
          max_loss_streak: 2,
          buy_hold_return: 0.05,
          excess_vs_buy_hold: -0.02,
        }}
      />,
    )
    const table = screen.getByRole('table', { name: '交易分析' })
    expect(table.querySelectorAll('tbody tr').length).toBe(15)
    expect(table.textContent).toContain('最长连续盈利4 笔')
    // The rows that carry a definition state it in text as well as on hover.
    const notes = screen.getByText('指标说明 · 5 项').closest('details')
    expect(notes?.querySelectorAll('dt').length).toBe(5)
    expect(notes?.textContent).toContain('盈亏比盈利回合的盈亏之和除以亏损回合的亏损之和')
    expect(table.textContent).toContain('2.60')
    expect(table.textContent).not.toContain('样本')
    expect(table.textContent).toContain('交易分析')
    expect(table.textContent).toContain('已扣除买卖两侧的成交费用')
    expect(table.textContent).toContain('未扣费用')
    expect(table.querySelector('tbody')?.textContent).toContain('在场时间62.0%')
    expect(table.querySelector('tbody')?.textContent).toContain('盈利 / 亏损次数2 / 1')
    expect(table.querySelector('tbody')?.textContent).toContain('相对买入持有-2.00%')
  })
})
