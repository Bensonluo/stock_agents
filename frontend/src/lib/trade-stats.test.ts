import { describe, expect, it } from 'vitest'
import { readTradeStats, tradeStatReadings } from './trade-stats'

describe('readTradeStats', () => {
  it('reads the readings the route states', () => {
    expect(
      readTradeStats({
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
        sqn: 1.34,
        sqn_trades: 5,
        max_win_streak: 2,
        max_loss_streak: 0,
        buy_hold_return: 0.05,
        excess_vs_buy_hold: -0.02,
      }),
    ).toEqual({
      wonTrades: 2,
      lostTrades: 1,
      profitFactor: 3.5,
      avgTrade: 12.5,
      avgWin: 27.5,
      avgLoss: -30,
      payoffRatio: 0.916667,
      largestWin: 30,
      largestLoss: -30,
      avgBarsHeld: 4.4,
      timeInMarket: 0.62,
      sqn: 1.34,
      sqnTrades: 5,
      maxWinStreak: 2,
      maxLossStreak: 0,
      buyHoldReturn: 0.05,
      excessVsBuyHold: -0.02,
    })
  })

  it('returns null when a result states nothing', () => {
    expect(readTradeStats(undefined)).toBeNull()
    expect(readTradeStats(null)).toBeNull()
    expect(tradeStatReadings(readTradeStats(null))).toEqual([])
  })

  it('leaves a reading out when it is null or not a finite number', () => {
    const stats = readTradeStats({ won_trades: 2, profit_factor: null, avg_trade: NaN })
    expect(stats).toMatchObject({ lostTrades: 0, profitFactor: null, avgTrade: null })
  })
})

describe('tradeStatReadings', () => {
  it('signs the amounts in the unit the stock is priced in', () => {
    const stats = readTradeStats({ won_trades: 1, lost_trades: 1, avg_trade: 12.5, avg_loss: -30 })
    expect(tradeStatReadings(stats, '600519').slice(2, 5)).toMatchObject([
      { value: '+¥12.50' },
      { value: '—' },
      { value: '-¥30.00' },
    ])
    expect(tradeStatReadings(stats, '00700.HK')[2]?.value).toBe('+HK$12.50')
  })

  it('lists the trade analysis rows with a dash for what the run cannot state', () => {
    const rows = tradeStatReadings(
      readTradeStats({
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
        sqn: 1.34,
        sqn_trades: 5,
        max_win_streak: 2,
        max_loss_streak: 0,
        buy_hold_return: 0.05,
        excess_vs_buy_hold: -0.02,
      }),
    )
    expect(rows.length).toBe(15)
    expect(rows[10]).toMatchObject({ label: 'SQN 系统质量数', value: '1.34 · 样本 5 笔' })
    expect(rows.map((row) => `${row.label}|${row.value}`)).toEqual([
      '盈利 / 亏损次数|2 / 1',
      '盈亏比|3.50',
      '平均每笔盈亏|+$12.50',
      '平均盈利|+$27.50',
      '平均亏损|-$30.00',
      '平均盈利 / 平均亏损|0.92',
      '单笔最大盈利|+$30.00',
      '单笔最大亏损|-$30.00',
      '平均持有|4.4 bar',
      '在场时间|62.0%',
      'SQN 系统质量数|1.34 · 样本 5 笔',
      '最长连续盈利|2 笔',
      '最长连续亏损|0 笔',
      '买入持有收益|+5.00%',
      '相对买入持有|-2.00%',
    ])
  })

  it('shows a dash for every reading a run with no closed trade cannot state', () => {
    const rows = tradeStatReadings(readTradeStats({}))
    expect(rows.every((row) => row.value === '—')).toBe(true)
  })
})
