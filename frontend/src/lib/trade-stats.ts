// The distribution of a single-symbol backtest's round trips, as the legacy
// route states it under `trade_stats`. Each reading is a number, or absent /
// null when the run cannot state it (no loss to average, no fill stating how
// long a position was held, a response written before the readings were).

import { moneySymbol } from '@/lib/format'

export interface TradeStats {
  wonTrades: number
  lostTrades: number
  profitFactor: number | null
  avgTrade: number | null
  avgWin: number | null
  avgLoss: number | null
  payoffRatio: number | null
  largestWin: number | null
  largestLoss: number | null
  avgBarsHeld: number | null
  timeInMarket: number | null
  sqn: number | null
  sqnTrades: number
  maxWinStreak: number | null
  maxLossStreak: number | null
  buyHoldReturn: number | null
  excessVsBuyHold: number | null
}

export interface TradeStatReading {
  label: string
  value: string
  title?: string
}

const finite = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) ? value : null

export function readTradeStats(payload: unknown): TradeStats | null {
  if (!payload || typeof payload !== 'object') return null
  const raw = payload as Record<string, unknown>
  return {
    wonTrades: finite(raw.won_trades) ?? 0,
    lostTrades: finite(raw.lost_trades) ?? 0,
    profitFactor: finite(raw.profit_factor),
    avgTrade: finite(raw.avg_trade),
    avgWin: finite(raw.avg_win),
    avgLoss: finite(raw.avg_loss),
    payoffRatio: finite(raw.payoff_ratio),
    largestWin: finite(raw.largest_win),
    largestLoss: finite(raw.largest_loss),
    avgBarsHeld: finite(raw.avg_bars_held),
    timeInMarket: finite(raw.time_in_market),
    sqn: finite(raw.sqn),
    sqnTrades: finite(raw.sqn_trades) ?? 0,
    maxWinStreak: finite(raw.max_win_streak),
    maxLossStreak: finite(raw.max_loss_streak),
    buyHoldReturn: finite(raw.buy_hold_return),
    excessVsBuyHold: finite(raw.excess_vs_buy_hold),
  }
}

const money = (value: number, sign: string): string =>
  `${value >= 0 ? `+${sign}` : `-${sign}`}${Math.abs(value).toFixed(2)}`

const pct = (value: number): string => `${value >= 0 ? '+' : ''}${(value * 100).toFixed(2)}%`

const ratio = (value: number): string => value.toFixed(2)

const held = (value: number): string => `${value.toFixed(1)} bar`

const share = (value: number): string => `${(value * 100).toFixed(1)}%`

const DASH = '—'

const trades = (value: number): string => `${value} 笔`

// Under SQN_MIN_TRADES closed trades the number has little to stand on, so
// the row names how many it was read off.
const SQN_MIN_TRADES = 30

const sqnReading = (sqn: number, trades: number): string =>
  `${sqn.toFixed(2)}${trades < SQN_MIN_TRADES ? ` · 样本 ${trades} 笔` : ''}`

/** The readings as a strategy report's trade analysis lists them, in the stock's own money. */
export function tradeStatReadings(stats: TradeStats | null, symbol = 'AAPL'): TradeStatReading[] {
  if (!stats) return []
  const count = stats.wonTrades + stats.lostTrades
  const sign = moneySymbol(symbol)
  return [
    {
      label: '盈利 / 亏损次数',
      value: count > 0 ? `${stats.wonTrades} / ${stats.lostTrades}` : DASH,
    },
    {
      label: '盈亏比',
      value: stats.profitFactor === null ? DASH : ratio(stats.profitFactor),
      title: '盈利回合的盈亏之和除以亏损回合的亏损之和',
    },
    { label: '平均每笔盈亏', value: stats.avgTrade === null ? DASH : money(stats.avgTrade, sign) },
    { label: '平均盈利', value: stats.avgWin === null ? DASH : money(stats.avgWin, sign) },
    { label: '平均亏损', value: stats.avgLoss === null ? DASH : money(stats.avgLoss, sign) },
    {
      label: '平均盈利 / 平均亏损',
      value: stats.payoffRatio === null ? DASH : ratio(stats.payoffRatio),
    },
    { label: '单笔最大盈利', value: stats.largestWin === null ? DASH : money(stats.largestWin, sign) },
    { label: '单笔最大亏损', value: stats.largestLoss === null ? DASH : money(stats.largestLoss, sign) },
    { label: '平均持有', value: stats.avgBarsHeld === null ? DASH : held(stats.avgBarsHeld) },
    {
      label: '在场时间',
      value: stats.timeInMarket === null ? DASH : share(stats.timeInMarket),
      title: '持有仓位的 bar 数占回测 bar 数的比例，按各笔平仓记录的持有 bar 数相加',
    },
    {
      label: 'SQN 系统质量数',
      value: stats.sqn === null ? DASH : sqnReading(stats.sqn, stats.sqnTrades),
      title: '平仓笔数的平方根乘以各笔盈亏的均值，再除以各笔盈亏的总体标准差；平仓不足 30 笔时读数不稳，行内标注样本笔数',
    },
    {
      label: '最长连续盈利',
      value: stats.maxWinStreak === null ? DASH : trades(stats.maxWinStreak),
      title: '按平仓顺序数出的最长一段连续盈利回合；只抵掉成本的回合计为亏损',
    },
    {
      label: '最长连续亏损',
      value: stats.maxLossStreak === null ? DASH : trades(stats.maxLossStreak),
      title: '按平仓顺序数出的最长一段连续亏损回合；只抵掉成本的回合计为亏损',
    },
    {
      label: '买入持有收益',
      value: stats.buyHoldReturn === null ? DASH : pct(stats.buyHoldReturn),
    },
    {
      label: '相对买入持有',
      value: stats.excessVsBuyHold === null ? DASH : pct(stats.excessVsBuyHold),
    },
  ]
}
