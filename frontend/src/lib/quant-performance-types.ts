export type PaperBenchmarkSource = 'override' | 'mandate_universe' | 'market_default'

export type PaperBenchmarkStatus = 'ok' | 'unavailable' | 'insufficient_overlap'

export interface PaperPortfolioMetrics {
  observations: number
  start_date: string | null
  end_date: string | null
  periods_per_year: number
  initial_cash: number
  current_equity: number
  peak_equity: number
  current_drawdown: number
  total_return: number
  period_return: number | null
  cagr: number | null
  volatility_annualized: number | null
  sharpe: number | null
  sortino: number | null
  calmar: number | null
  max_drawdown: number
  cvar_95_daily: number | null
  win_day_rate: number | null
  best_day: number | null
  worst_day: number | null
  // The account's own returns re-ordered into shuffled paths; null under 20 bars, absent on a response written before it was stated.
  monte_carlo?: Record<string, unknown> | null
  // How firmly the account's Sharpe ratio is read; null under 20 bars, absent on a response written before it was stated.
  tail_ratio?: number | null
  /** The bar return at the 5th percentile of the account curve's bars; absent on an older response. */
  var_95_daily?: number | null
  sharpe_band?: Record<string, unknown> | null
  stability?: number | null
  sharpe_above_zero_prob?: number | null
  /** The skew and the excess kurtosis of the account curve's bar returns; null when it states none. */
  skew?: number | null
  kurtosis?: number | null
  // The Sharpe and Sortino ratios under their autocorrelation penalty, the Omega ratio and the
  // Kelly fraction of the account's own curve; each reads null when the curve is too short to
  // state it, absent on a response written before it was stated.
  risk_adjusted?: Record<string, unknown> | null
  /** The Omega ratio at each annual threshold, the account curve's. */
  omega_curve?: { run?: unknown; benchmark?: unknown } | null
  /** How many rolling quarter- and year-length windows of the account curve made money, and their extremes. */
  rolling_windows?: Record<string, unknown> | null
  // The drawdown readings of the account's own curve; null under 2 marks or when the curve cannot state one, absent on a response written before it was stated.
  longest_underwater_bars?: number | null
  ending_underwater_bars?: number | null
  ulcer_index?: number | null
  martin_ratio?: number | null
  recovery_factor?: number | null
  gain_to_pain_ratio?: number | null
  // The best and the worst calendar period of the account's curve and how many of
  // each length made money; null under two marks, absent on an older response.
  period_extremes?: Record<string, unknown> | null
  win_periods?: Record<string, unknown> | null
}

export interface PaperBenchmarkComparison {
  status: PaperBenchmarkStatus
  benchmark_ticker: string | null
  benchmark_source: PaperBenchmarkSource
  benchmark_unavailable: boolean
  overlap_observations: number
  periods_per_year: number
  sample_warning: string | null
  portfolio_period_return: number | null
  benchmark_period_return: number | null
  cumulative_active_return: number | null
  annualized_active_return: number | null
  tracking_error: number | null
  information_ratio: number | null
  beta: number | null
  alpha_annualized: number | null
  correlation: number | null
  r_squared: number | null
  upside_capture: number | null
  downside_capture: number | null
  capture_ratio: number | null
  batting_average: number | null
  benchmark_max_drawdown: number | null
  drawdown_reduction: number | null
  // The benchmark's own rolling-window readings over the account's dates; None without a benchmark.
  benchmark_rolling_windows?: Record<string, unknown> | null
}

export interface PaperPnlBridge {
  initial_cash: number
  current_equity: number
  total_pnl: number
  total_return: number
  realized_trading_pnl: number
  unrealized_pnl: number
  dividend_income: number
  split_cash_pnl: number
  reconciliation_residual: number
}

export interface PaperExecutionActivity {
  rebalance_count: number
  fills_count: number
  orders_total: number
  orders_rejected: number
  rejection_rate: number
  total_turnover: number
  avg_rebalance_turnover: number
  annualized_turnover: number | null
  corporate_actions_count: number
}

export interface PaperSymbolAttributionItem {
  symbol: string
  status: 'open' | 'closed'
  current_shares: number
  current_weight: number
  realized_pnl: number
  unrealized_pnl: number
  dividend_income: number
  split_cash_pnl: number
  net_pnl: number
  return_contribution: number
  friction_paid: number
  traded_notional: number
  fills_count: number
}

export interface PaperSymbolAttribution {
  items: PaperSymbolAttributionItem[]
  total_symbols: number
  omitted_symbols: number
}

export interface PaperPerformanceCurvePoint {
  date: string
  equity: number
  drawdown: number
  daily_return: number | null
  benchmark?: number
  active_return?: number
}

export type PaperLedgerTable = 'fills' | 'orders' | 'corporate_actions'

export interface PaperLedgerHistory {
  /** Row cap applied to each ledger-table read; null when the reads were uncapped. */
  rows_limit: number | null
  /** False when a ledger table returned exactly the cap, so older rows may be excluded. */
  complete: boolean
  truncated_tables: PaperLedgerTable[]
}

export interface PaperPerformanceResponse {
  account_id: string
  market: string
  portfolio_metrics: PaperPortfolioMetrics
  benchmark_comparison: PaperBenchmarkComparison
  pnl_bridge: PaperPnlBridge
  cost_attribution: {
    total_trades_sides: number
    total_traded_notional: number
    total_commission_and_tax: number
    total_slippage_cost: number
    total_impact_cost: number
    total_friction: number
    friction_bps_of_initial_equity: number
    avg_friction_bps_per_side: number
  }
  execution_activity: PaperExecutionActivity
  symbol_attribution: PaperSymbolAttribution
  equity_curve: PaperPerformanceCurvePoint[]
  ledger_history: PaperLedgerHistory
}
