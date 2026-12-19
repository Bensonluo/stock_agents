// How the single-symbol backtest forms read a strategy the /strategies route states.
// The route names one in Chinese beside its English name; a strategy it names only in
// English keeps that name, so a route without the Chinese fields reads as it did.
export interface BacktestStrategy {
  name: string
  description: string
  description_zh?: string
}

export function backtestStrategyLabel(strategy: BacktestStrategy): string {
  return strategy.description_zh ?? strategy.description
}
