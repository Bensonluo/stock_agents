// The distribution of a single-symbol backtest's round trips, as the legacy
// route states it under `trade_stats`. Each reading is a number, or absent /
// null when the run cannot state it (no loss to average, no fill stating how
// long a position was held, a response written before the readings were).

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
    buyHoldReturn: finite(raw.buy_hold_return),
    excessVsBuyHold: finite(raw.excess_vs_buy_hold),
  }
}

const money = (value: number): string =>
  `${value >= 0 ? '+$' : '-$'}${Math.abs(value).toFixed(2)}`

const pct = (value: number): string => `${value >= 0 ? '+' : ''}${(value * 100).toFixed(2)}%`

const ratio = (value: number): string => value.toFixed(2)

const held = (value: number): string => `${value.toFixed(1)} bar`

const DASH = '—'

/** The readings as a strategy report's trade analysis lists them: 11 rows. */
export function tradeStatReadings(stats: TradeStats | null): TradeStatReading[] {
  if (!stats) return []
  const count = stats.wonTrades + stats.lostTrades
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
    { label: '平均每笔盈亏', value: stats.avgTrade === null ? DASH : money(stats.avgTrade) },
    { label: '平均盈利', value: stats.avgWin === null ? DASH : money(stats.avgWin) },
    { label: '平均亏损', value: stats.avgLoss === null ? DASH : money(stats.avgLoss) },
    {
      label: '平均盈利 / 平均亏损',
      value: stats.payoffRatio === null ? DASH : ratio(stats.payoffRatio),
    },
    { label: '单笔最大盈利', value: stats.largestWin === null ? DASH : money(stats.largestWin) },
    { label: '单笔最大亏损', value: stats.largestLoss === null ? DASH : money(stats.largestLoss) },
    { label: '平均持有', value: stats.avgBarsHeld === null ? DASH : held(stats.avgBarsHeld) },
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
