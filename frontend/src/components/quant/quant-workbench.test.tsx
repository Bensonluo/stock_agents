// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type {
  FactorEvalResponse,
  OMSAccount,
  OMSAccountDetail,
  OMSRebalanceResponse,
  PaperMandate,
  QuantBacktestResponse,
  QuantCatalog,
  WalkForwardResponse,
} from '@/lib/quant-api'
import { MAX_CUSTOM_SYMBOLS } from '@/lib/quant-api'
import { enterOutsideBounds } from '@/test/form'

const mockCatalog: QuantCatalog = {
  factors: [
    {
      name: 'momentum_6_1',
      family: 'momentum',
      min_bars: 126,
      description: '6-1 month cross-sectional momentum',
    },
    {
      name: 'low_volatility_60d',
      family: 'volatility',
      min_bars: 60,
      description: 'Negated 60-day realized volatility',
    },
  ],
  strategies: [
    {
      id: 'cross_sectional',
      name: 'Cross-Sectional Multi-Factor',
      family: 'cross_sectional',
      description: 'Multi-factor alpha sleeve',
    },
    {
      id: 'defensive',
      name: 'Defensive Risk Parity / HRP',
      family: 'defensive',
      description: 'Low-volatility defensive sleeve',
    },
  ],
  allocation_methods: ['risk_parity', 'hrp', 'inv_vol', 'equal'],
  universes: {
    us_core_leaders: {
      id: 'us_core_leaders',
      name: 'US Large-Cap Cross-Sector Leaders',
      market: 'us',
      description: '12 liquid US equities',
      benchmark: '^GSPC',
      symbols: ['AAPL', 'MSFT', 'NVDA', 'JPM'],
      sectors: { AAPL: 'Technology', MSFT: 'Technology', NVDA: 'Technology', JPM: 'Financials' },
    },
  },
}

const mockFactorRes: FactorEvalResponse = {
  data_meta: {
    universe: 'us_core_leaders',
    market: 'us',
    bars: 252,
    loaded_symbols: ['AAPL', 'MSFT', 'NVDA', 'JPM'],
    failed_symbols: [],
  },
  tearsheets: {
    momentum_6_1: {
      factor_name: 'momentum_6_1',
      execution: 'next_open',
      rebalance_freq: null,
      evaluated_dates: 200,
      mean_coverage: 0.95,
      turnover: {
        rank_autocorr_1d: 0.94,
        rank_autocorr_5d: 0.85,
        top_quantile_turnover_1d: 0.08,
      },
      horizons: {
        '20': {
          ic: {
            runs: 180,
            ic_mean: 0.062,
            ic_std: 0.107,
            icir: 0.58,
            t_stat: 7.78,
            t_stat_nw: 2.75,
            ic_positive_rate: 0.61,
          },
          quantiles: {
            n_quantiles: 4,
            periods: 180,
            long_short_mean: 0.0185,
            long_short_t_stat: 2.4,
            monotonicity: 0.8,
            mean_returns: { Q1: -0.005, Q2: 0.002, Q3: 0.007, Q4: 0.0135 },
          },
        },
      },
    },
  },
  correlation_matrix: {
    momentum_6_1: { momentum_6_1: 1.0, low_volatility_60d: -0.15 },
    low_volatility_60d: { momentum_6_1: -0.15, low_volatility_60d: 1.0 },
  },
}

const mockBacktestRes: QuantBacktestResponse = {
  data_meta: {
    universe: 'us_core_leaders',
    market: 'us',
    bars: 3,
    loaded_symbols: ['AAPL', 'MSFT'],
    failed_symbols: [],
  },
  equity_curve: [
    { date: '2025-01-02', equity: 1000000, cash: 200000, return: 0, drawdown: 0, turnover: 0.4, benchmark: 1000000 },
    { date: '2025-01-03', equity: 1015000, cash: 200000, return: 0.015, drawdown: 0, turnover: 0, benchmark: 1005000 },
    { date: '2025-01-06', equity: 1028000, cash: 200000, return: 0.0128, drawdown: 0, turnover: 0, benchmark: 1010000 },
    { date: '2025-01-31', equity: 1030000, cash: 200000, return: 0.002, drawdown: 0, turnover: 0, benchmark: 1012000 },
    { date: '2025-02-28', equity: 980000, cash: 200000, return: -0.0485, drawdown: 0.0485, turnover: 0, benchmark: 1000000 },
  ],
  drawdown_episodes: [
    {
      peak_date: '2025-01-03',
      trough_date: '2025-01-31',
      recovery_date: '2025-02-28',
      depth: 0.0812,
      bars_to_trough: 21,
      bars_to_recover: 38,
      sleeve_contributions: null,
      sleeve_blend: null,
    },
    {
      peak_date: '2025-03-03',
      trough_date: '2025-03-14',
      recovery_date: null,
      depth: 0.035,
      bars_to_trough: 9,
      bars_to_recover: null,
      sleeve_contributions: null,
      sleeve_blend: null,
    },
  ],
  metrics: {
    total_return: 0.142,
    cagr: 0.138,
    sharpe: 1.62,
    sortino: 2.31,
    max_drawdown: -0.064,
    calmar: 2.15,
    longest_underwater_bars: 38,
    ending_underwater_bars: 12,
    ulcer_index: 0.0312,
    recovery_factor: 0.33,
    gain_to_pain_ratio: 1.12,
    martin_ratio: 4.42,
    rolling_windows_63: 180,
    rolling_positive_share_63: 0.611111,
    min_track_record_bars: 268.2,
    track_record_bars: 504,
    stability: 0.91,
    sharpe_above_zero_prob: 0.9341,
    tail_ratio: 1.37,
    beta: 1.12,
    alpha_annualized: 0.031,
    upside_capture: 0.86,
    downside_capture: 0.62,
    capture_ratio: 1.39,
    batting_average: 0.52,
    benchmark_correlation: 0.84,
    benchmark_r_squared: 0.71,
    benchmark_max_drawdown: 0.182,
    drawdown_reduction: 0.034,
    rolling_windows_252: null,
    rolling_positive_share_252: null,
    annualized_volatility: 0.085,
  },
  cost_attribution: {
    total_trades_sides: 24,
    total_traded_notional: 2400000,
    total_commission_and_tax: 820,
    total_slippage_cost: 610,
    total_impact_cost: 340,
    total_friction: 1770,
    friction_bps_of_initial_equity: 17.7,
    avg_friction_bps_per_side: 7.38,
  },
  sleeve_attribution: {
    sleeves: {
      cross_sectional: {
        avg_weight: 0.52,
        annualized_return: 0.16,
        annualized_volatility: 0.12,
        sharpe: 1.33,
        cumulative_return_contribution: 0.081,
      },
      defensive: {
        avg_weight: 0.48,
        annualized_return: 0.11,
        annualized_volatility: 0.07,
        sharpe: 1.57,
        cumulative_return_contribution: 0.055,
      },
    },
    diversification_ratio: 1.24,
    portfolio_annualized_volatility: 0.085,
    correlation_matrix: {
      cross_sectional: { cross_sectional: 1.0, defensive: 0.35 },
      defensive: { cross_sectional: 0.35, defensive: 1.0 },
    },
  },
  sleeve_weights_history: [
    { date: '2025-01-02', cross_sectional: 0.52, defensive: 0.48 },
  ],
  latest_weights: { AAPL: 0.22, MSFT: 0.19 },
  trades: [
    {
      date: '2025-01-02',
      symbol: 'AAPL',
      action: 'buy',
      shares: 1000,
      price: 190.2,
      gross_value: 190200,
      commission_and_tax: 40,
      slippage_cost: 95,
      impact_cost: 30,
    },
  ],
  trades_total: 24,
  blocked_orders: [],
  blocked_orders_total: 0,
  manifest: {
    strategy: 'multi_strategy:risk_parity',
    data_sha256: 'abc123def456',
    code_commit: '916c7b0',
  },
}

const mockWalkForwardRes: WalkForwardResponse = {
  data_meta: {
    universe: 'us_core_leaders',
    market: 'us',
    bars: 280,
    loaded_symbols: ['AAPL', 'MSFT'],
    failed_symbols: [],
  },
  folds: [
    {
      fold: 0,
      train_start: '2024-01-02',
      train_end: '2024-08-15',
      test_start: '2024-08-22',
      test_end: '2024-11-15',
      purge_bars: 5,
      selected_candidate: 'defensive',
      train_sharpe: 1.45,
      test_sharpe: 1.18,
      test_return: 0.042,
    },
  ],
  oos_equity: [
    { date: '2024-08-22', equity: 1000000, return: 0 },
    { date: '2024-11-15', equity: 1042000, return: 0.042 },
  ],
  oos_drawdown_episodes: [
    {
      peak_date: '2024-06-03',
      trough_date: '2024-08-23',
      recovery_date: null,
      depth: 0.072,
      bars_to_trough: 58,
      bars_to_recover: null,
      sleeve_contributions: null,
      sleeve_blend: null,
    },
  ],
  oos_metrics: {
    total_return: 0.042,
    sharpe: 1.18,
    max_drawdown: -0.031,
    longest_underwater_bars: 41,
    ending_underwater_bars: 0,
    ulcer_index: 0.021,
  
    rolling_windows_252: 40,
    min_track_record_bars: 480.7,
    track_record_bars: 285,
    rolling_positive_share_252: 0.425,
    beta: 0.61,
    alpha_annualized: 0.048,
    upside_capture: 0.58,
    downside_capture: 0.44,
    capture_ratio: 1.32,
    batting_average: 0.47,
    benchmark_correlation: 0.79,
    benchmark_r_squared: 0.62,
    benchmark_max_drawdown: 0.205,
    drawdown_reduction: -0.012,
  },
  configs_tested: 2,
  trial_sharpes: [1.45, 0.92],
  deflated_sharpe: {
    status: 'ok',
    dsr: 0.89,
    sharpe_annualized: 1.18,
    sr0_annualized: 0.42,
    n_trials: 2,
    trial_sharpe_std_annualized: 0.37,
    oos_bars: 60,
    skew: -0.1,
    kurtosis: 3.1,
  },
  is_vs_oos_degradation: 0.27,
  walk_forward_efficiency: { ratio: 0.624, folds_read: 3, folds_total: 6 },
}

const mockAccountDetail: OMSAccountDetail = {
  account: {
    account_id: 'desk-us-1',
    name: 'US Multi-Strat Desk',
    market: 'us',
    initial_cash: 250000,
    cash: 150000,
    equity: 255000,
    peak_equity: 258000,
    drawdown: 0.0116,
    kill_switch_active: false,
    positions: [
      {
        symbol: 'AAPL',
        shares: 500,
        avg_cost: 200,
        bought_today: 0,
        last_price: 210,
        market_value: 105000,
        unrealized_pnl: 5000,
      },
    ],
  },
  // The account carries no daily-cycle mandate; the automation card renders its empty state.
  mandate: null,
  orders: [],
  fills: [
    {
      client_order_id: 'reb-1:buy:AAPL',
      symbol: 'AAPL',
      side: 'buy',
      shares: 500,
      fill_price: 200,
      gross_value: 100000,
      commission_and_tax: 25,
      slippage_cost: 50,
      impact_cost: 12,
      realized_pnl: 0,
      filled_at: '2026-12-03',
    },
  ],
  nav_history: [
    {
      account_id: 'desk-us-1',
      as_of: '2026-12-03',
      equity: 255000,
      cash: 150000,
      market_value: 105000,
      drawdown: 0.0116,
      daily_return: 0.02,
      positions_count: 1,
      turnover: 0.4,
    },
  ],
  corporate_actions: [
    {
      action_id: 'ca-1',
      account_id: 'desk-us-1',
      symbol: 'AAPL',
      ex_date: '2026-12-02',
      action_type: 'dividend',
      value: 0.25,
      entitled_shares: 500,
      shares_before: 500,
      shares_after: 500,
      share_delta: 0,
      avg_cost_before: 200,
      avg_cost_after: 200,
      cash_delta: 125,
      source: 'yfinance',
      description: 'Cash dividend 0.2500',
      applied_at: '2026-12-02T16:00:00Z',
    },
  ],
}

// What the automation card sends for its untouched form: every catalog sleeve and the
// neutral defaults, once a universe is chosen.
const mockMandate: PaperMandate = {
  enabled: true,
  universe: 'us_core_leaders',
  symbols: [],
  period: '2y',
  strategies: ['cross_sectional', 'defensive'],
  allocation_method: 'risk_parity',
  rebalance_freq: 'monthly',
  regime_tilts: true,
  target_vol: 0.12,
  soft_drawdown: 0.1,
  hard_drawdown: 0.2,
  max_single_weight: 0.25,
  max_sector_weight: 0.4,
  max_drawdown_kill_switch: 0.2,
  turnover_deadband: 0.005,
  fit_target_to_capital: true,
  selection_buffer: 0,
}

const mockRebalanceRes: OMSRebalanceResponse = {
  rebalance_id: 'reb-live-1',
  account: mockAccountDetail.account,
  target_weights: { AAPL: 0.25 },
  planned_orders: [],
  fills: mockAccountDetail.fills,
  rejected: [
    {
      client_order_id: 'reb-live-1:buy:NVDA',
      symbol: 'NVDA',
      side: 'buy',
      shares: 100,
      violations: ['max_sector_weight:Technology=0.4500>0.4000'],
    },
  ],
  nav_snapshot: mockAccountDetail.nav_history[0],
  signal_meta: null,
}

const mocks = vi.hoisted(() => ({
  getCatalog: vi.fn(),
  evaluateFactors: vi.fn(),
  runBacktest: vi.fn(),
  runWalkForward: vi.fn(),
  listAccounts: vi.fn(),
  createAccount: vi.fn(),
  getAccountDetail: vi.fn(),
  setKillSwitch: vi.fn(),
  rebalanceAccount: vi.fn(),
  setMandate: vi.fn(),
  deleteMandate: vi.fn(),
  markToMarketLive: vi.fn(),
  runDailyCycle: vi.fn(),
  getCycleStatus: vi.fn(),
  getCycleHistory: vi.fn(),
  getAccountPerformance: vi.fn(),
}))

vi.mock('@/lib/quant-api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/quant-api')>()
  return {
    ...actual,
    QUANT_API: {
      ...actual.QUANT_API,
      ...mocks,
    },
  }
})
// The paper panel states the run trace and the holding differences of the
// account it has loaded; an account with neither states two empty readings.
vi.mock('@/lib/trace-api', () => ({
  fetchTraces: vi.fn(async () => ({ traces: [] })),
  fetchDeviations: vi.fn(async () => ({ deviations: [], pending_review: false })),
}))

import { FactorLabPanel } from './FactorLabPanel'
import { MultiStrategyPanel } from './MultiStrategyPanel'
import { WalkForwardPanel } from './WalkForwardPanel'
import { PaperOMSPanel } from './PaperOMSPanel'
import { metricLabelZh } from '@/lib/metric-label-zh'

describe('Quant Workbench panels', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.getCatalog.mockResolvedValue(mockCatalog)
    mocks.evaluateFactors.mockResolvedValue(mockFactorRes)
    mocks.runBacktest.mockResolvedValue(mockBacktestRes)
    mocks.runWalkForward.mockResolvedValue(mockWalkForwardRes)
    mocks.listAccounts.mockResolvedValue({ accounts: [mockAccountDetail.account] })
    mocks.getAccountDetail.mockResolvedValue(mockAccountDetail)
    mocks.setKillSwitch.mockResolvedValue({ ...mockAccountDetail.account, kill_switch_active: true })
    mocks.rebalanceAccount.mockResolvedValue(mockRebalanceRes)
    mocks.getCycleStatus.mockResolvedValue({
      scheduler: { enabled: false, time: '16:00', next_run_at: null },
      last_run_at: null,
      last_result: null,
      running: false,
    })
    mocks.getCycleHistory.mockResolvedValue({ runs: [], count: 0, limit: 10 })
    mocks.getAccountPerformance.mockResolvedValue({
      account_id: 'desk-us-1',
      market: 'us',
      portfolio_metrics: {
        observations: 1,
        start_date: '2026-04-01',
        end_date: '2026-04-01',
        periods_per_year: 252,
        initial_cash: 1000000,
        current_equity: 1010000,
        peak_equity: 1020000,
        current_drawdown: 0.0098,
        total_return: 0.01,
        period_return: null,
        cagr: null,
        volatility_annualized: null,
        sharpe: null,
        sortino: null,
        calmar: null,
        max_drawdown: 0.0098,
        cvar_95_daily: null,
        win_day_rate: null,
        best_day: null,
        worst_day: null,
      },
      benchmark_comparison: {
        status: 'insufficient_overlap',
        benchmark_ticker: '^GSPC',
        benchmark_source: 'market_default',
        benchmark_unavailable: false,
        overlap_observations: 0,
        periods_per_year: 252,
        sample_warning: null,
        portfolio_period_return: null,
        benchmark_period_return: null,
        cumulative_active_return: null,
        annualized_active_return: null,
        tracking_error: null,
        information_ratio: null,
        beta: null,
        alpha_annualized: null,
        correlation: null,
        r_squared: null,
        upside_capture: null,
        downside_capture: null,
        capture_ratio: null,
        batting_average: null,
        benchmark_max_drawdown: null,
        drawdown_reduction: null,
      },
      pnl_bridge: {
        initial_cash: 1000000,
        current_equity: 1010000,
        total_pnl: 10000,
        total_return: 0.01,
        realized_trading_pnl: 0,
        unrealized_pnl: 10000,
        dividend_income: 0,
        split_cash_pnl: 0,
        reconciliation_residual: 0,
      },
      cost_attribution: {
        total_trades_sides: 0,
        total_traded_notional: 0,
        total_commission_and_tax: 0,
        total_slippage_cost: 0,
        total_impact_cost: 0,
        total_friction: 0,
        friction_bps_of_initial_equity: 0,
        avg_friction_bps_per_side: 0,
      },
      execution_activity: {
        rebalance_count: 0,
        fills_count: 0,
        orders_total: 0,
        orders_rejected: 0,
        rejection_rate: 0,
        total_turnover: 0,
        avg_rebalance_turnover: 0,
        annualized_turnover: null,
        corporate_actions_count: 1,
      },
      symbol_attribution: { items: [], total_symbols: 0, omitted_symbols: 0 },
      equity_curve: [],
      ledger_history: { rows_limit: 5000, complete: true, truncated_tables: [] },
    })
  })

  it('FactorLabPanel runs Alphalens evaluation and renders IC + correlation matrix', async () => {
    render(<FactorLabPanel catalog={mockCatalog} />)
    // The chosen factors state their description in text, not only on a button's hover.
    const chosen = screen.getByRole('list', { name: '已选因子的说明' })
    expect(chosen.textContent).toContain('momentum_6_1 · 6-1 month cross-sectional momentum')
    fireEvent.click(screen.getByRole('button', { name: '开始检验' }))

    expect(await screen.findByText('0.0620')).toBeInTheDocument()
    expect(screen.getByText('2.75')).toBeInTheDocument()
    // A symmetric correlation matrix renders the off-diagonal value in both mirrored cells.
    expect(screen.getAllByText('-0.15')).toHaveLength(2)
    expect(mocks.evaluateFactors).toHaveBeenCalledTimes(1)
    expect(mocks.evaluateFactors).toHaveBeenCalledWith(
      expect.objectContaining({
        universe: 'us_core_leaders',
        factors: ['momentum_6_1', 'low_volatility_60d'],
        horizons: [5, 10, 20],
      })
    )
  })

  it('MultiStrategyPanel runs portfolio backtest and renders attribution and manifest', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    // The chosen strategies state their description in text, not only on a button's hover.
    expect(screen.getByRole('list', { name: '已选策略的说明' }).textContent).toContain('Defensive Risk Parity / HRP · Low-volatility defensive sleeve')
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect(await screen.findByText('1.62')).toBeInTheDocument()
    expect(screen.getByText('1.24x')).toBeInTheDocument()
    expect(screen.getByText(/abc123def456/)).toBeInTheDocument()
    expect(mocks.runBacktest).toHaveBeenCalledTimes(1)
  })

  it('MultiStrategyPanel states how long the run stayed under water', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect(await screen.findByText('38 根(期末仍有 12 根未修复)')).toBeInTheDocument()
  })

  it('MultiStrategyPanel states the rolling windows that made money', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      metrics: {
        ...mockBacktestRes.metrics,
        rolling_extremes: { '63': { best: 0.061, best_end: '2024-03-28', worst: -0.0423, worst_end: '2024-06-14' }, '252': null },
      },
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    // A card is named in Chinese on the page and read here by the label its surface states.
    const read = async (label: string) =>
      (await screen.findByText(metricLabelZh(label), { exact: true })).nextElementSibling?.textContent
    expect(await read('Positive 3M Windows')).toBe('61.1% / 180')
    expect(await read('Positive 1Y Windows')).toBe('—')
    expect(await read('Best 3M Window')).toBe('+6.10% (2024-03-28)')
    expect(await read('Worst 3M Window')).toBe('-4.23% (2024-06-14)')
    expect(await read('Best 1Y Window')).toBe('—')
  })

  it('states a request that failed without a message in Chinese', async () => {
    mocks.runBacktest.mockRejectedValueOnce('gateway timeout')
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('组合回测失败')
    cleanup()

    mocks.runWalkForward.mockRejectedValueOnce('gateway timeout')
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('滚动前推检验失败')
    expect(screen.getByRole('checkbox', { name: '训练窗口逐折扩展' })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: '滚动前推历史窗口' })).toBeInTheDocument()
  })

  it('WalkForwardPanel states the rolling year windows of the out-of-sample equity', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))

    // A card is named in Chinese on the page and read here by the label its surface states.
    const read = async (label: string) =>
      (await screen.findByText(metricLabelZh(label), { exact: true })).nextElementSibling?.textContent
    expect(await read('OOS Positive 1Y Windows')).toBe('42.5% / 40')
    expect(await read('OOS Positive 3M Windows')).toBe('—')
    expect(await read('OOS Best 1Y Window')).toBe('—')
    expect(await read('OOS Worst 1Y Window')).toBe('—')
  })

  it('MultiStrategyPanel states the track record the Sharpe needs', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    // A card is named in Chinese on the page and read here by the label its surface states.
    const read = async (label: string) =>
      (await screen.findByText(metricLabelZh(label), { exact: true })).nextElementSibling?.textContent
    expect(await read('Min Track Record')).toBe('269 / 504 根')
  })

  it('MultiStrategyPanel states no track record when the result carries none', async () => {
    mockBacktestRes.metrics.min_track_record_bars = null
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    // A card is named in Chinese on the page and read here by the label its surface states.
    const read = async (label: string) =>
      (await screen.findByText(metricLabelZh(label), { exact: true })).nextElementSibling?.textContent
    expect(await read('Min Track Record')).toBe('—')
  })

  it('WalkForwardPanel states the track record the out-of-sample Sharpe falls short of', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))

    // A card is named in Chinese on the page and read here by the label its surface states.
    const read = async (label: string) =>
      (await screen.findByText(metricLabelZh(label), { exact: true })).nextElementSibling?.textContent
    expect(await read('OOS Min Track Record')).toBe('需要 481 根，已跑 285 根')
  })

  const PERIOD_EXTREMES = {
    D: { best: 0.0123, best_period: '2025-01-03', worst: -0.0201, worst_period: '2025-02-28', benchmark: null },
    W: {
      best: 0.03,
      best_period: '2025-W01',
      worst: -0.0485,
      worst_period: '2025-W05',
      benchmark: {
        best: 0.011,
        best_period: '2025-W02',
        worst: -0.0119,
        worst_period: '2025-W05',
      },
    },
    M: { best: 0.028, best_period: '2025-01', worst: -0.0485, worst_period: '2025-02', benchmark: null },
    Q: null,
    Y: null,
  }

  it('MultiStrategyPanel states the best and worst calendar period of the run and its benchmark', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      metrics: { ...mockBacktestRes.metrics, period_extremes: PERIOD_EXTREMES },
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    const table = await screen.findByRole('table', { name: '各周期最好与最差收益' })
    const rows = within(table).getAllByRole('row').slice(1).map((row) => row.textContent)
    expect(rows).toEqual([
      '日+1.23% (2025-01-03)-2.01% (2025-02-28)——',
      '周+3.00% (2025-W01)-4.85% (2025-W05)+1.10% (2025-W02)-1.19% (2025-W05)',
      '月+2.80% (2025-01)-4.85% (2025-02)——',
    ])
  })

  const WIN_PERIODS = {
    D: { wins: 112, periods: 240, benchmark: { wins: 120, periods: 240 } },
    W: { wins: 28, periods: 49, benchmark: null },
  }

  it('MultiStrategyPanel states the share of calendar periods that made money', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      metrics: { ...mockBacktestRes.metrics, win_periods: WIN_PERIODS },
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    const table = await screen.findByRole('table', { name: '各周期赚钱占比' })
    const rows = within(table).getAllByRole('row').slice(1).map((row) => row.textContent)
    expect(rows).toEqual(['日46.7% (112 / 240)50.0% (120 / 240)', '周57.1% (28 / 49)—'])
  })

  it('MultiStrategyPanel states no winning-period table when the result carries none', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('最短业绩记录', { exact: true })

    expect(screen.queryByRole('table', { name: '各周期赚钱占比' })).not.toBeInTheDocument()
  })

  it('WalkForwardPanel states the share of out-of-sample periods that made money', async () => {
    mocks.runWalkForward.mockResolvedValue({
      ...mockWalkForwardRes,
      oos_metrics: { ...mockWalkForwardRes.oos_metrics, win_periods: WIN_PERIODS },
    })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))

    const table = await screen.findByRole('table', { name: '样本外各周期赚钱占比' })
    expect(within(table).getAllByRole('row')[2].textContent).toBe('周57.1% (28 / 49)—')
  })

  it('MultiStrategyPanel states no period table when the result carries none', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('最短业绩记录', { exact: true })

    expect(screen.queryByRole('table', { name: '各周期最好与最差收益' })).not.toBeInTheDocument()
  })

  it('WalkForwardPanel states the best and worst period of the out-of-sample equity', async () => {
    mocks.runWalkForward.mockResolvedValue({
      ...mockWalkForwardRes,
      oos_metrics: { ...mockWalkForwardRes.oos_metrics, period_extremes: PERIOD_EXTREMES },
    })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))

    const table = await screen.findByRole('table', { name: '样本外各周期最好与最差收益' })
    const rows = within(table).getAllByRole('row').slice(1).map((row) => row.textContent)
    expect(rows).toHaveLength(3)
    expect(rows[1]).toContain('+3.00% (2025-W01)')
    expect(rows[1]).toContain('-1.19% (2025-W05)')
  })

  it('MultiStrategyPanel states calendar month and year returns off the equity curve', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    const table = await screen.findByRole('table', { name: '区间收益' })
    const row = within(table).getByRole('row', { name: /2025/ }).textContent ?? ''
    expect(row).toContain('2025')
    expect(row).toContain('3.00%')
    expect(row).toContain('-4.85%')
    expect(row).toContain('-2.00%')
    expect(within(table).getAllByText('—')).toHaveLength(10)
  })

  it('MultiStrategyPanel lists the deepest drawdown episodes with their dates and lengths', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    const table = await screen.findByRole('table', { name: '最深回撤' })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows[0].textContent).toContain('2025-01-03')
    expect(rows[0].textContent).toContain('8.12%')
    expect(rows[0].textContent).toContain('38')
    expect(rows[1].textContent).toContain('尚未修复')
  })

  it('MultiStrategyPanel states no drawdown episodes when the result carries none', async () => {
    mockBacktestRes.drawdown_episodes = undefined
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('最短业绩记录', { exact: true })

    expect(screen.queryByRole('table', { name: '最深回撤' })).not.toBeInTheDocument()
  })

  it('MultiStrategyPanel states the run against its benchmark', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByRole('heading', { name: '相对基准' })

    const section = screen.getByRole('heading', { name: '相对基准' }).parentElement as HTMLElement
    const cards = [...section.querySelectorAll('[data-metric-label]')].map(
      (el) => `${(el as HTMLElement).dataset.metricLabel} ${el.nextElementSibling?.textContent}`,
    )
    expect(cards).toEqual([
      'Beta 1.12',
      'Alpha (Annual) 3.10%',
      'Upside Capture 0.86x',
      'Downside Capture 0.62x',
      'Capture Ratio 1.39x',
      'Batting Average 52.0%',
      'Correlation 0.84',
      'R² 0.71',
      'Tracking Error —',
      'Information Ratio —',
    ])
  })

  it('MultiStrategyPanel states no benchmark section when the run had no benchmark reading', async () => {
    Object.assign(mockBacktestRes.metrics, { beta: null, alpha_annualized: null, upside_capture: null, downside_capture: null, capture_ratio: null, batting_average: null, benchmark_correlation: null, benchmark_r_squared: null, benchmark_max_drawdown: null, drawdown_reduction: null })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('最短业绩记录', { exact: true })

    expect(screen.queryByRole('heading', { name: '相对基准' })).not.toBeInTheDocument()
    expect(
      screen.queryByRole('heading', { name: '基准回撤与窗口' }),
    ).not.toBeInTheDocument()
    // The curve still carries a benchmark path, so the beta chart says it is short.
    expect(screen.getByText('与基准共享的 bar 不足 126 根，不画滚动 beta')).toBeInTheDocument()
  })

  const fallCards = (title: string) => {
    const section = screen.getByRole('heading', { name: title }).parentElement as HTMLElement
    return [...section.querySelectorAll('[data-metric-label]')].map(
      (el) => `${(el as HTMLElement).dataset.metricLabel} ${el.nextElementSibling?.textContent}`,
    )
  }

  it('MultiStrategyPanel states the fall against the benchmark in a group of its own', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    // Stated on their own: an earlier test may have taken the readings off the fixture.
    Object.assign(mockBacktestRes.metrics, { benchmark_max_drawdown: 0.182, drawdown_reduction: 0.034 })
    await screen.findByRole('heading', { name: '基准回撤与窗口' })

    expect(fallCards('基准回撤与窗口')).toEqual([
      'Benchmark Max Drawdown 18.20%',
      'Drawdown Reduction +3.40%',
    ])
  })

  it('WalkForwardPanel states the out-of-sample fall against the benchmark in a group of its own', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))
    await screen.findByRole('heading', { name: '样本外基准回撤与窗口' })

    expect(fallCards('样本外基准回撤与窗口')).toEqual([
      'OOS Benchmark Max Drawdown 20.50%',
      'OOS Drawdown Reduction -1.20%',
    ])
  })
  it('MultiStrategyPanel draws no rolling beta when the curve carries no benchmark path', async () => {
    Object.assign(mockBacktestRes, {
      equity_curve: mockBacktestRes.equity_curve.map(({ benchmark: _benchmark, ...point }) => point),
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('最短业绩记录', { exact: true })

    expect(screen.queryByText(/滚动 beta/)).toBeNull()
  })

  it('WalkForwardPanel states the out-of-sample run against its benchmark and its deepest drawdown', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))
    await screen.findByRole('heading', { name: '样本外相对基准' })

    const section = screen.getByRole('heading', { name: '样本外相对基准' })
      .parentElement as HTMLElement
    const cards = [...section.querySelectorAll('[data-metric-label]')].map(
      (el) => `${(el as HTMLElement).dataset.metricLabel} ${el.nextElementSibling?.textContent}`,
    )
    expect(cards).toEqual([
      'OOS Beta 0.61',
      'OOS Alpha (Annual) 4.80%',
      'OOS Upside Capture 0.58x',
      'OOS Downside Capture 0.44x',
      'OOS Capture Ratio 1.32x',
      'OOS Batting Average 47.0%',
      'OOS Correlation 0.79',
      'OOS R² 0.62',
      'OOS Tracking Error —',
      'OOS Information Ratio —',
    ])
    const table = await screen.findByRole('table', { name: '最深回撤' })
    expect(within(table).getAllByRole('row')[1].textContent).toBe(
      '2024-06-032024-08-23尚未修复7.20%58尚未修复',
    )
  })

  it('WalkForwardPanel states the walk-forward efficiency and the folds it was read over', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))
    await screen.findByRole('heading', { name: '样本外相对基准' })

    const section = screen.getByRole('heading', { name: '搜索之后' })
      .parentElement as HTMLElement
    const cards = [...section.querySelectorAll('[data-metric-label]')].map(
      (el) => `${(el as HTMLElement).dataset.metricLabel} ${el.nextElementSibling?.textContent}`,
    )
    expect(cards).toContain('滚动前推效率 · 3 / 6 折 62.4%')
  })

  it('WalkForwardPanel states no efficiency card when no fold could be read', async () => {
    mockWalkForwardRes.walk_forward_efficiency = null
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))
    await screen.findByRole('heading', { name: '样本外相对基准' })

    expect(screen.queryByText(/滚动前推效率/)).not.toBeInTheDocument()
  })

  it('MultiStrategyPanel and WalkForwardPanel say so when the curve is short for a rolling Sharpe', async () => {
    const { unmount } = render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    const backtest = await screen.findByText('曲线不足 126 根 bar，不画滚动夏普比率')
    expect(backtest.tagName).toBe('P')
    unmount()

    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))
    const note = await screen.findByText('曲线不足 126 根 bar，不画样本外滚动夏普比率')
    expect(note.tagName).toBe('P')
  })

  it('MultiStrategyPanel and WalkForwardPanel say so when the curve is short for a rolling volatility', async () => {
    const { unmount } = render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    const backtest = await screen.findByText('曲线不足 126 根 bar，不画滚动波动率')
    expect(backtest.tagName).toBe('P')
    unmount()

    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))
    const note = await screen.findByText('曲线不足 126 根 bar，不画样本外滚动波动率')
    expect(note.tagName).toBe('P')
  })

  it('WalkForwardPanel says so when the out-of-sample curve is short for a rolling beta', async () => {
    mocks.runWalkForward.mockResolvedValue({
      ...mockWalkForwardRes,
      // stated apart on the wire: the panel lays the path on the curve by date
      oos_benchmark_equity: [
        { date: '2024-11-15', equity: 990_000 },
        { date: '2024-08-22', equity: 1_000_000 },
      ],
    })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))
    const note = await screen.findByText('与基准共享的 bar 不足 126 根，不画样本外滚动 beta')
    expect(note.tagName).toBe('P')
  })

  it('MultiStrategyPanel and WalkForwardPanel state the daily VaR and expected shortfall', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      metrics: {
        ...mockBacktestRes.metrics,
        var_95_daily: -0.006,
        cvar_95_daily: -0.011,
      },
    })
    const { unmount } = render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    expect(
      (await screen.findByText('VaR 95%(日度)', { exact: true })).nextElementSibling?.textContent,
    ).toBe('-0.60%')
    expect(screen.getByText('CVaR 95%(日度)', { exact: true }).nextElementSibling?.textContent).toBe(
      '-1.10%',
    )
    unmount()

    mocks.runWalkForward.mockResolvedValue({
      ...mockWalkForwardRes,
      oos_metrics: {
        ...mockWalkForwardRes.oos_metrics,
        var_95_daily: -0.006,
        cvar_95_daily: -0.011,
      },
    })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))
    expect(
      (await screen.findByText('样本外 VaR 95%(日度)', { exact: true })).nextElementSibling
        ?.textContent,
    ).toBe('-0.60%')
    expect(
      screen.getByText('样本外 CVaR 95%(日度)', { exact: true }).nextElementSibling?.textContent,
    ).toBe('-1.10%')
  })

  it('MultiStrategyPanel and WalkForwardPanel state the benchmark rolling windows', async () => {
    const benchmarkWindows = {
      rolling_windows_63: 180,
      rolling_positive_share_63: 0.54,
      rolling_windows_252: null,
      rolling_positive_share_252: null,
      rolling_extremes: { '63': null, '252': null },
    }
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      // Stated on their own: an earlier test may have taken the relative readings off the fixture.
      metrics: {
        beta: 1.12,
        alpha_annualized: 0.031,
        upside_capture: 0.86,
        downside_capture: 0.62,
        benchmark_rolling_windows: benchmarkWindows,
      },
    })
    const { unmount } = render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getAllByRole('button', { name: '开始组合回测' }).pop()!)
    expect(
      (await screen.findByText('基准 近 3 月窗口赚钱占比', { exact: true }, { timeout: 8000 }))
        .nextElementSibling?.textContent,
    ).toBe('54.0% / 180')
    expect(screen.queryByText('基准 近 1 年窗口赚钱占比')).toBeNull()
    unmount()

    mocks.runWalkForward.mockResolvedValue({
      ...mockWalkForwardRes,
      oos_metrics: {
        ...mockWalkForwardRes.oos_metrics,
        beta: 1.12,
        alpha_annualized: 0.031,
        upside_capture: 0.86,
        downside_capture: 0.62,
        benchmark_rolling_windows: benchmarkWindows,
      },
    })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getAllByRole('button', { name: '开始滚动前推检验' }).pop()!)
    expect(
      (await screen.findByText('样本外 基准 近 3 月窗口赚钱占比', { exact: true }, { timeout: 8000 }))
        .nextElementSibling?.textContent,
    ).toBe('54.0% / 180')
  })

  it('WalkForwardPanel states the consistency of its folds', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))
    await screen.findByRole('heading', { name: '样本外相对基准' })

    const note = screen.getByRole('note', { name: '折一致性' })
    expect(note.textContent).toBe('折一致性 · 1 折中 1 折赚钱 (100.0%)')
  })

  it('MultiStrategyPanel groups its metric cards under titled headings', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('最短业绩记录', { exact: true })

    const section = async (title: string) => {
      const heading = screen.getByRole('heading', { name: title })
      const wrap = heading.parentElement as HTMLElement
      return [...wrap.querySelectorAll('[data-metric-label]')].map((el) => (el as HTMLElement).dataset.metricLabel)
    }
    expect(await section('收益')).toEqual([
      'Total Return',
      'CAGR',
      'Positive 3M Windows',
      'Positive 1Y Windows',
      'Best 3M Window',
      'Worst 3M Window',
      'Best 1Y Window',
      'Worst 1Y Window',
    ])
    expect(await section('风险调整')).toEqual([
      'Sharpe',
      'Sortino',
      'Omega',
      'Kelly Fraction',
      'Common Sense Ratio',
      'Martin',
      'Min Track Record',
      'Prob. Sharpe > 0',
      'Stability',
      'Tail Ratio 95/5',
      'VaR 95% (Daily)',
      'CVaR 95% (Daily)',
      'Skew',
      'Kurtosis (excess)',
    ])
    expect(await section('回撤')).toEqual(['Max Drawdown', 'Longest Underwater', 'Ulcer Index', 'Recovery Factor', 'Gain-to-Pain (Monthly)'])
  })

  it('MultiStrategyPanel states the Sharpe ratio with its autocorrelation penalty', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      metrics: { ...mockBacktestRes.metrics, smart_sharpe: 0.84, smart_sortino: 1.1, autocorr_penalty: 1.09, common_sense_ratio: 1.86 },
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    // A card is named in Chinese on the page and read here by the label its surface states.
    const read = async (label: string) =>
      (await screen.findByText(metricLabelZh(label), { exact: true })).nextElementSibling?.textContent
    expect(await read('Smart Sharpe')).toBe('0.84')
    expect(await read('Smart Sortino')).toBe('1.10')
    expect(await read('Common Sense Ratio')).toBe('1.86x')
    expect(await read('Autocorr Penalty')).toBe('1.09x')
  })

  it('WalkForwardPanel states the out-of-sample Sharpe ratio with its autocorrelation penalty', async () => {
    mocks.runWalkForward.mockResolvedValue({
      ...mockWalkForwardRes,
      oos_metrics: { ...mockWalkForwardRes.oos_metrics, smart_sharpe: 0.5, smart_sortino: 0.55, autocorr_penalty: 1.2, common_sense_ratio: 0.9 },
    })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))

    // A card is named in Chinese on the page and read here by the label its surface states.
    const read = async (label: string) =>
      (await screen.findByText(metricLabelZh(label), { exact: true })).nextElementSibling?.textContent
    expect(await read('OOS Smart Sharpe')).toBe('0.50')
    expect(await read('OOS Smart Sortino')).toBe('0.55')
    expect(await read('OOS Common Sense Ratio')).toBe('0.90x')
    expect(await read('OOS Autocorr Penalty')).toBe('1.20x')
  })

  it('MultiStrategyPanel states the Sortino ratio with its autocorrelation penalty', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      metrics: { ...mockBacktestRes.metrics, smart_sortino: 1.1, autocorr_penalty: 1.09 },
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect(await screen.findByText('自相关调整后索提诺', { exact: true })).toBeInTheDocument()
  })

  it('WalkForwardPanel states the out-of-sample Sortino ratio with its autocorrelation penalty', async () => {
    mocks.runWalkForward.mockResolvedValue({
      ...mockWalkForwardRes,
      oos_metrics: { ...mockWalkForwardRes.oos_metrics, smart_sortino: 0.62, autocorr_penalty: 1.2 },
    })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))

    expect((await screen.findByText('样本外 自相关调整后索提诺', { exact: true })).nextElementSibling?.textContent).toBe('0.62')
  })

  it('a result that states no penalty adds no card', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('索提诺比率', { exact: true })

    expect(screen.queryByText('自相关调整后夏普', { exact: true })).not.toBeInTheDocument()
    expect(screen.queryByText('自相关调整后索提诺', { exact: true })).not.toBeInTheDocument()
    expect(screen.queryByText('自相关惩罚', { exact: true })).not.toBeInTheDocument()
  })

  it('MultiStrategyPanel states the omega ratio of the run', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      metrics: { ...mockBacktestRes.metrics, omega_ratio: 1.37 },
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect((await screen.findByText('Omega 比率', { exact: true })).nextElementSibling?.textContent).toBe('1.37x')
  })

  it('WalkForwardPanel states the omega ratio of the out-of-sample equity', async () => {
    mocks.runWalkForward.mockResolvedValue({
      ...mockWalkForwardRes,
      oos_metrics: { ...mockWalkForwardRes.oos_metrics, omega_ratio: 0.62 },
    })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))

    expect((await screen.findByText('样本外 Omega 比率', { exact: true })).nextElementSibling?.textContent).toBe('0.62x')
  })

  it('a run that never lost states no omega and the card reads a dash', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect((await screen.findByText('Omega 比率', { exact: true })).nextElementSibling?.textContent).toBe('—')
  })

  it('MultiStrategyPanel draws the omega curve of the run beside its benchmark', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      metrics: {
        ...mockBacktestRes.metrics,
        omega_curve: { run: [[0, 1.08], [0.025, 0.9]], benchmark: [[0, 1.2], [0.05, 0.8]] },
      },
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    await screen.findByRole('heading', { name: 'Omega 曲线' })
    expect(screen.getByText(/橙色虚线为基准/)).toBeInTheDocument()
  })

  it('WalkForwardPanel states the out-of-sample omega curve in words when it holds one point', async () => {
    mocks.runWalkForward.mockResolvedValue({
      ...mockWalkForwardRes,
      oos_metrics: { ...mockWalkForwardRes.oos_metrics, omega_curve: { run: [[0, 0.62]], benchmark: null } },
    })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))

    expect(await screen.findByText('样本外 Omega 曲线：0% 门槛处的 Omega 为 0.62x，没有哪根 bar 越过更高的门槛。')).toBeInTheDocument()
  })

  it('a result that states no omega curve draws none', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('索提诺比率', { exact: true })

    expect(screen.queryByRole('heading', { name: 'Omega 曲线' })).not.toBeInTheDocument()
  })

  it('MultiStrategyPanel states the Kelly fraction of the run', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      metrics: { ...mockBacktestRes.metrics, kelly_fraction: 0.37 },
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect((await screen.findByText('凯利比例', { exact: true })).nextElementSibling?.textContent).toBe('37.0%')
  })

  it('WalkForwardPanel states a negative out-of-sample Kelly fraction with its sign and a dash when none', async () => {
    mocks.runWalkForward.mockResolvedValue({
      ...mockWalkForwardRes,
      oos_metrics: { ...mockWalkForwardRes.oos_metrics, kelly_fraction: -0.12 },
    })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))

    expect((await screen.findByText('样本外 凯利比例', { exact: true })).nextElementSibling?.textContent).toBe('-12.0%')
  })

  it('WalkForwardPanel groups its out-of-sample cards under titled headings', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))
    await screen.findByText('样本外 最短业绩记录', { exact: true })

    const labels = (title: string) =>
      [
        ...[
          ...(screen.getByRole('heading', { name: title }).parentElement?.querySelectorAll(
            '[data-metric-label]',
          ) ?? []),
        ],
      ].map((el) => (el as HTMLElement).dataset.metricLabel)
    expect(labels('样本外表现')).toEqual(['OOS Return', 'OOS Sharpe', 'OOS Stability', 'OOS Tail Ratio 95/5', 'OOS VaR 95% (Daily)', 'OOS CVaR 95% (Daily)', 'OOS Skew', 'OOS Kurtosis (excess)', 'OOS Omega', 'OOS Kelly Fraction', 'OOS Common Sense Ratio', 'IS → OOS Degradation'])
    expect(labels('样本外证据')).toEqual([
      'OOS Min Track Record',
      'OOS Prob. Sharpe > 0',
      'OOS Positive 3M Windows',
      'OOS Positive 1Y Windows',
      'OOS Best 3M Window',
      'OOS Worst 3M Window',
      'OOS Best 1Y Window',
      'OOS Worst 1Y Window',
    ])
  })

  it('MultiStrategyPanel states the ulcer index and the Martin ratio', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect(await screen.findByText('3.12%')).toBeInTheDocument()
    expect(screen.getByText('4.42')).toBeInTheDocument()
  })

  it('MultiStrategyPanel states no underwater reading when the result carries none', async () => {
    mocks.runBacktest.mockResolvedValueOnce({
      ...mockBacktestRes,
      metrics: { ...mockBacktestRes.metrics, longest_underwater_bars: undefined },
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect(await screen.findByText('1.62')).toBeInTheDocument()
    expect(screen.getByText('最长水下时间').nextElementSibling?.textContent).toBe('—')
  })

  it('WalkForwardPanel displays purged folds and Deflated Sharpe Ratio diagnostics', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: /开始滚动前推检验/i }))

    expect(await screen.findByText('89.0%')).toBeInTheDocument()
    expect(screen.getByText('defensive')).toBeInTheDocument()
    expect(mocks.runWalkForward).toHaveBeenCalledTimes(1)
  })

  it('WalkForwardPanel names its fold table in Chinese', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))

    const table = await screen.findByRole('table', { name: '样本外各折' })
    expect(within(table).getAllByRole('columnheader').map((head) => head.textContent)).toEqual([
      '折',
      '训练窗口',
      '测试窗口',
      '入选策略',
      '训练夏普比率',
      '样本外夏普比率',
      '样本外收益',
    ])
  })

  it('the backtest result and the walk-forward panel state the Sharpe band', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      metrics: { ...mockBacktestRes.metrics, sharpe_band: { samples: 1000, p5: 1.2, median: 1.6, p95: 1.85 } },
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect((await screen.findByText('夏普 95% 区间', { exact: true })).nextElementSibling?.textContent).toBe('1.20 – 1.85')
  })

  it('WalkForwardPanel states the band of the out-of-sample Sharpe', async () => {
    mocks.runWalkForward.mockResolvedValue({
      ...mockWalkForwardRes,
      oos_metrics: { ...mockWalkForwardRes.oos_metrics, sharpe_band: { samples: 980, p5: 0.4, median: 0.9, p95: 1.3 } },
    })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))

    expect((await screen.findByText('样本外 夏普 95% 区间', { exact: true })).nextElementSibling?.textContent).toBe('0.40 – 1.30')
  })

  it('the backtest result states the return against its losses', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      metrics: { ...mockBacktestRes.metrics, recovery_factor: 0.846123, gain_to_pain_ratio: -0.5 },
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    // A card is named in Chinese on the page and read here by the label its surface states.
    const read = async (label: string) =>
      (await screen.findByText(metricLabelZh(label), { exact: true })).nextElementSibling?.textContent
    expect(await read('Recovery Factor')).toBe('0.85')
    expect(await read('Gain-to-Pain (Monthly)')).toBe('-0.50')
  })

  it('the backtest result states its stability, and a dash without the reading', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect((await screen.findByText('曲线稳定性', { exact: true })).nextElementSibling?.textContent).toBe('0.91')

    mocks.runBacktest.mockResolvedValue({ ...mockBacktestRes, metrics: { ...mockBacktestRes.metrics, stability: undefined } })
    cleanup()
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect((await screen.findByText('曲线稳定性', { exact: true })).nextElementSibling?.textContent).toBe('—')
  })

  it('WalkForwardPanel states the stability of the stitched out-of-sample curve', async () => {
    mocks.runWalkForward.mockResolvedValue({ ...mockWalkForwardRes, oos_metrics: { ...mockWalkForwardRes.oos_metrics, stability: 0.88 } })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))

    expect((await screen.findByText('样本外 曲线稳定性', { exact: true })).nextElementSibling?.textContent).toBe('0.88')
  })

  it('the backtest result and the walk-forward panel state the probability the Sharpe is above zero', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect((await screen.findByText('夏普高于零的概率', { exact: true })).nextElementSibling?.textContent).toBe('93.4%')

    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      metrics: { ...mockBacktestRes.metrics, sharpe_above_zero_prob: undefined },
    })
    cleanup()
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    expect((await screen.findByText('夏普高于零的概率', { exact: true })).nextElementSibling?.textContent).toBe('—')
  })

  it('WalkForwardPanel states the probability over its stitched out-of-sample curve', async () => {
    mocks.runWalkForward.mockResolvedValue({
      ...mockWalkForwardRes,
      oos_metrics: { ...mockWalkForwardRes.oos_metrics, sharpe_above_zero_prob: 0.6402 },
    })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))

    expect((await screen.findByText('样本外 夏普高于零的概率', { exact: true })).nextElementSibling?.textContent).toBe('64.0%')
  })

  it('the backtest result states its tail ratio', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      metrics: { ...mockBacktestRes.metrics, tail_ratio: 1.37 },
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect((await screen.findByText('尾部比率 95/5', { exact: true })).nextElementSibling?.textContent).toBe('1.37x')
  })

  it('the backtest result states the drawdowns of the shuffled paths', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      metrics: {
        ...mockBacktestRes.metrics,
        monte_carlo: { sims: 1000, max_drawdown_median: 0.09, max_drawdown_p95: 0.14, run_max_drawdown_share: 0.4 },
      },
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    // A card is named in Chinese on the page and read here by the label its surface states.
    const read = async (label: string) =>
      (await screen.findByText(metricLabelZh(label), { exact: true })).nextElementSibling?.textContent
    expect(await read('Shuffled Max Drawdown')).toBe('9.00%')
    expect(await read('Shuffled Max Drawdown (95th)')).toBe('14.00%')
    expect(await read("Shuffled Paths Drawing This Run's")).toBe('40.00%')
  })

  it('WalkForwardPanel states the drawdown readings of the stitched out-of-sample equity', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))

    // A card is named in Chinese on the page and read here by the label its surface states.
    const read = async (label: string) =>
      (await screen.findByText(metricLabelZh(label), { exact: true })).nextElementSibling?.textContent
    expect(await read('OOS Max Drawdown')).toBe('-3.10%')
    expect(await read('OOS Longest Underwater')).toBe('41 根')
    expect(await read('OOS Ulcer Index')).toBe('2.10%')
    expect(await read('OOS Recovery Factor')).toBe('—')
    expect(await read('OOS Gain-to-Pain (Monthly)')).toBe('—')
  })

  it('WalkForwardPanel states the drawdowns of the shuffled out-of-sample paths', async () => {
    mocks.runWalkForward.mockResolvedValue({
      ...mockWalkForwardRes,
      oos_metrics: {
        ...mockWalkForwardRes.oos_metrics,
        monte_carlo: { sims: 1000, max_drawdown_median: 0.05, max_drawdown_p95: 0.08, run_max_drawdown_share: 0.6 },
      },
    })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))

    // A card is named in Chinese on the page and read here by the label its surface states.
    const read = async (label: string) =>
      (await screen.findByText(metricLabelZh(label), { exact: true })).nextElementSibling?.textContent
    expect(await read('OOS Shuffled Max Drawdown')).toBe('5.00%')
    expect(await read('OOS Shuffled Max Drawdown (95th)')).toBe('8.00%')
    expect(await read("OOS Shuffled Paths Drawing This Run's")).toBe('60.00%')
  })

  it('WalkForwardPanel sends the cadence it is given and restates it from the result', async () => {
    mocks.runWalkForward.mockResolvedValue({ ...mockWalkForwardRes, rebalance_freq: 'biweekly' })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.change(screen.getByLabelText('调仓频率'), { target: { value: 'biweekly' } })
    fireEvent.click(screen.getByRole('button', { name: /开始滚动前推检验/i }))

    expect(await screen.findByRole('note', { name: '调仓频率' })).toHaveTextContent(
      '调仓频率：双周，每一折相同'
    )
    expect(mocks.runWalkForward).toHaveBeenCalledWith(expect.objectContaining({ rebalance_freq: 'biweekly' }))
  })

  it('WalkForwardPanel starts at a monthly cadence and shows no cadence note when the result states none', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: /开始滚动前推检验/i }))
    await screen.findAllByText('折')

    expect(mocks.runWalkForward).toHaveBeenCalledWith(expect.objectContaining({ rebalance_freq: 'monthly' }))
    expect(screen.queryByRole('note', { name: '调仓频率' })).not.toBeInTheDocument()
  })

  it('WalkForwardPanel asks for the overfitting reading only when its switch is on', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: /开始滚动前推检验/i }))
    await screen.findAllByText('折')

    expect(mocks.runWalkForward).toHaveBeenLastCalledWith(expect.objectContaining({ estimate_pbo: false }))
    expect(screen.queryByRole('note', { name: 'Probability of backtest overfitting' })).toBeNull()

    mocks.runWalkForward.mockResolvedValue({
      ...mockWalkForwardRes,
      pbo: { pbo: 0.25, combinations: 20, blocks: 6, blocks_left_out: 1, strategies: 4, median_logit: -0.3 },
    })
    fireEvent.click(screen.getByLabelText('估计回测过拟合概率(PBO)'))
    fireEvent.click(screen.getByRole('button', { name: /开始滚动前推检验/i }))

    expect(await screen.findByRole('note', { name: 'Probability of backtest overfitting' })).toHaveTextContent(
      'In 5 of 20 splits'
    )
    expect(mocks.runWalkForward).toHaveBeenLastCalledWith(expect.objectContaining({ estimate_pbo: true }))
  })

  it('requests the input archive only when explicitly checked', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: /开始滚动前推检验/i }))
    await screen.findAllByText('折')
    expect(mocks.runWalkForward.mock.lastCall?.[0]).not.toHaveProperty('export_inputs')
    fireEvent.click(screen.getByLabelText('生成本次行情输入档案'))
    fireEvent.click(screen.getByRole('button', { name: /开始滚动前推检验/i }))
    expect(mocks.runWalkForward).toHaveBeenLastCalledWith(expect.objectContaining({ export_inputs: true }))
  })

  it('WalkForwardPanel keeps the hurdle and the trial count apart on the card', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: /开始滚动前推检验/i }))

    expect(await screen.findByText('0.42')).toBeInTheDocument()
    expect(screen.getByText('SR0 门槛 · 2 次试验')).toBeInTheDocument()
    expect(screen.queryByText('SR0 门槛 · N 次试验')).toBeNull()
  })

  it('WalkForwardPanel names no trial count when the result carries no deflated Sharpe reading', async () => {
    mocks.runWalkForward.mockResolvedValue({ ...mockWalkForwardRes, deflated_sharpe: null })
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: /开始滚动前推检验/i }))

    expect(await screen.findByText('SR0 门槛')).toBeInTheDocument()
    expect(screen.queryByText(/trials/)).toBeNull()
  })

  it('WalkForwardPanel names a trial per buffer beside each candidate', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.change(screen.getByLabelText('试用的选股缓冲'), {
      target: { value: '0.25, 0.5' },
    })
    fireEvent.click(screen.getByRole('button', { name: /开始滚动前推检验/i }))

    expect(await screen.findByText('89.0%')).toBeInTheDocument()
    expect(mocks.runWalkForward).toHaveBeenCalledWith(
      expect.objectContaining({
        candidates: expect.arrayContaining(['cross_sectional@buffer=0.25', 'defensive@buffer=0.5']),
      }),
    )
    expect(mocks.runWalkForward.mock.calls[0][0].candidates).toHaveLength(6)
  })

  it('WalkForwardPanel sends the candidates as selected while no buffer is named', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: /开始滚动前推检验/i }))

    expect(await screen.findByText('89.0%')).toBeInTheDocument()
    expect(mocks.runWalkForward.mock.calls[0][0].candidates).not.toEqual(
      expect.arrayContaining([expect.stringContaining('@buffer=')]),
    )
  })

  it('WalkForwardPanel refuses a buffer list it cannot send', async () => {
    render(<WalkForwardPanel catalog={mockCatalog} />)
    fireEvent.change(screen.getByLabelText('试用的选股缓冲'), {
      target: { value: '0.1, 0.2, 0.3, 0.4, 0.5' },
    })
    fireEvent.click(screen.getByRole('button', { name: /开始滚动前推检验/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/最多尝试 4 个选股缓冲/)
    expect(mocks.runWalkForward).not.toHaveBeenCalled()
  })

  it('MultiStrategyPanel blocks an over-long custom symbol list before sending a request', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    const tooMany = Array.from({ length: MAX_CUSTOM_SYMBOLS + 1 }, (_, i) => `SYM${i}`).join(',')
    fireEvent.change(screen.getByLabelText('自定义代码(选填)'), { target: { value: tooMany } })
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/最多 50 个/)
    expect(mocks.runBacktest).not.toHaveBeenCalled()
  })

  it('MultiStrategyPanel sends the selection buffer and restates it from the result', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      selection_buffer: { buffer: 0.3, strategies: ['cross_sectional'] },
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.change(screen.getByLabelText('选股缓冲'), { target: { value: '0.3' } })
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect(await screen.findByText('选股缓冲 · 30%(Cross-Sectional Multi-Factor)')).toBeInTheDocument()
    expect(mocks.runBacktest).toHaveBeenCalledWith(expect.objectContaining({ selection_buffer: 0.3 }))
  })

  it('MultiStrategyPanel reads the other frequencies when asked, and restates them from the result', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      rebalance_neighbours: {
        run: 'monthly',
        rows: [
          { rebalance_freq: 'monthly', sharpe: 1.216, total_return: 0.1273 },
          { rebalance_freq: 'daily', sharpe: 0.8496, total_return: 0.1006 },
          { rebalance_freq: 'weekly', sharpe: 1.1042, total_return: 0.118 },
          { rebalance_freq: 'biweekly', sharpe: 1.0098, total_return: 0.1011 },
        ],
      },
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByLabelText('同时对比其他调仓频率'))
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    const note = await screen.findByRole('note', { name: '调仓频率对照' })
    expect(note).toHaveTextContent('本次为每月')
    expect(note).toHaveTextContent('本次的 1.22 是其中较高的。')
    expect(mocks.runBacktest).toHaveBeenCalledWith(expect.objectContaining({ rebalance_neighbours: true }))
  })

  it('MultiStrategyPanel can run at a daily cadence, which the neighbours read beside the others', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.change(screen.getByLabelText('调仓频率'), { target: { value: 'daily' } })
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('1.62')

    expect(mocks.runBacktest).toHaveBeenCalledWith(expect.objectContaining({ rebalance_freq: 'daily' }))
  })

  it('MultiStrategyPanel leaves the neighbours out of a request that does not ask', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('1.62')

    expect(mocks.runBacktest.mock.calls[0][0]).not.toHaveProperty('rebalance_neighbours')
    expect(screen.queryByRole('note', { name: '调仓频率对照' })).not.toBeInTheDocument()
  })

  it('MultiStrategyPanel starts at no buffer and shows no note when the result states none', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('1.62')

    expect(mocks.runBacktest).toHaveBeenCalledWith(expect.objectContaining({ selection_buffer: 0 }))
    expect(screen.queryByText(/选股缓冲 ·/)).not.toBeInTheDocument()
  })

  it.each([
    ['MultiStrategyPanel', '开始组合回测', '1.62'],
    ['WalkForwardPanel', /开始滚动前推检验/i, '89.0%'],
  ])('%s restates the unpriced tail bars from its result', async (_name, button, ready) => {
    const tail = { names: 300, bars: 301, last: '2026-12-18' }
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      data_meta: { ...mockBacktestRes.data_meta, unpriced_tail_bars: tail },
    })
    mocks.runWalkForward.mockResolvedValue({
      ...mockWalkForwardRes,
      data_meta: { ...mockWalkForwardRes.data_meta, unpriced_tail_bars: tail },
    })
    const Panel = _name === 'MultiStrategyPanel' ? MultiStrategyPanel : WalkForwardPanel
    render(<Panel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: button }))
    await screen.findByText(ready)

    const note = screen.getByRole('note', { name: '未定价行情' })
    expect(note).toHaveTextContent('未定价行情 · 300 只 · 301 根')
    expect(note).toHaveTextContent('最晚到 2026-12-18 的 bar')
  })

  it('MultiStrategyPanel shows no unpriced tail note when the result states none', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('1.62')

    expect(screen.queryByRole('note', { name: '未定价行情' })).toBeNull()
  })

  it('MultiStrategyPanel names the sleeve and cost cards in Chinese', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('1.62')

    expect(screen.getByText('各策略的贡献')).toBeInTheDocument()
    expect(screen.getByText('摩擦成本与期末持仓')).toBeInTheDocument()
    expect(screen.getByText('期末持仓权重')).toBeInTheDocument()
    expect(screen.getByText('24 笔成交 / 0 笔被拦截')).toBeInTheDocument()
  })

  it('MultiStrategyPanel reads each sleeve as the Chinese name the catalog states', async () => {
    const catalog = {
      ...mockCatalog,
      strategies: mockCatalog.strategies.map((s) => ({ ...s, name_zh: `${s.id} 中文` })),
    }
    render(<MultiStrategyPanel catalog={catalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('1.62')

    // The attribution table's row, the correlation table's column and the weights chart's legend.
    const cells = screen.getAllByRole('cell', { name: 'cross_sectional 中文' })
    expect(cells).toHaveLength(2)
    expect(screen.getAllByRole('columnheader', { name: 'defensive 中文' })).toHaveLength(1)
    expect(screen.queryByRole('cell', { name: 'cross_sectional' })).toBeNull()
  })

  it('MultiStrategyPanel links each stock it ends up holding to its research pages', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('1.62')

    // The weights are listed by weight, largest first.
    const [aapl, msft] = screen.getAllByRole('link', { name: '个股研究' })
    expect(aapl).toHaveAttribute('href', '/?symbols=AAPL')
    expect(msft).toHaveAttribute('href', '/?symbols=MSFT')
    expect(screen.getAllByRole('link', { name: '个股回测' })[1]).toHaveAttribute(
      'href',
      '/backtest?symbol=MSFT'
    )
  })

  it('PaperOMSPanel sends the selection buffer of a manual rebalance and starts at none', async () => {
    render(<PaperOMSPanel catalog={mockCatalog} />)
    fireEvent.click(await screen.findByRole('button', { name: /按最新信号调仓/ }))
    await waitFor(() =>
      expect(mocks.rebalanceAccount).toHaveBeenCalledWith(
        'desk-us-1',
        expect.objectContaining({ selection_buffer: 0 })
      )
    )

    fireEvent.change(screen.getByLabelText('调仓选股缓冲'), { target: { value: '0.3' } })
    fireEvent.click(screen.getByRole('button', { name: /按最新信号调仓/ }))

    await waitFor(() =>
      expect(mocks.rebalanceAccount).toHaveBeenLastCalledWith(
        'desk-us-1',
        expect.objectContaining({ selection_buffer: 0.3 })
      )
    )
  })

  it('PaperOMSPanel refuses a selection buffer outside 0 to 1 before sending', async () => {
    render(<PaperOMSPanel catalog={mockCatalog} />)
    await screen.findByRole('button', { name: /按最新信号调仓/ })
    enterOutsideBounds(screen.getByLabelText('调仓选股缓冲'), '1.5')
    fireEvent.click(screen.getByRole('button', { name: /按最新信号调仓/ }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/选股缓冲需在 0 到 1 之间/)
    expect(mocks.rebalanceAccount).not.toHaveBeenCalled()
  })

  it('MultiStrategyPanel states the target and the book at the end of the run', async () => {
    mocks.runBacktest.mockResolvedValue({
      ...mockBacktestRes,
      latest_target: { AAPL: 0.4, MSFT: 0.3 },
      latest_weights: { AAPL: 0.36, MSFT: 0.2 },
      latest_target_executed: true,
    })
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    const note = await screen.findByRole('note', { name: '期末对照' })
    expect(note).toHaveTextContent('期末对照 · 目标仓位 70% · 实际持仓 56%')
    expect(note).toHaveTextContent('不足一手的零头没有买入')
  })

  it('MultiStrategyPanel shows no end-of-run note when the result states no target', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByText('1.62')

    expect(screen.queryByRole('note', { name: '期末对照' })).toBeNull()
  })

  it('MultiStrategyPanel refuses a selection buffer outside 0 to 1 before sending', async () => {
    render(<MultiStrategyPanel catalog={mockCatalog} />)
    enterOutsideBounds(screen.getByLabelText('选股缓冲'), '1.5')
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/选股缓冲需在 0 到 1 之间/)
    expect(mocks.runBacktest).not.toHaveBeenCalled()
  })

  it('PaperOMSPanel loads account, toggles kill switch, and displays risk-gate rejections on rebalance', async () => {
    render(<PaperOMSPanel catalog={mockCatalog} />)
    const activate = await screen.findByRole('button', { name: /启动熔断/ })
    // The desk name is rendered twice by design: once per account-list row and once as the detail heading.
    expect(screen.getAllByText('US Multi-Strat Desk').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('公司行为(显示 1 / 1 笔)')).toBeInTheDocument()
    expect(screen.getByText('0.2500/sh')).toBeInTheDocument()

    fireEvent.click(activate)
    expect(await screen.findByRole('button', { name: /解除熔断/ })).toBeInTheDocument()
    expect(screen.getByText('熔断中')).toBeInTheDocument()
    expect(mocks.setKillSwitch).toHaveBeenCalledWith('desk-us-1', true)

    fireEvent.click(screen.getByRole('button', { name: /按最新信号调仓/ }))
    expect(await screen.findByText(/max_sector_weight/)).toBeInTheDocument()
    expect(mocks.rebalanceAccount).toHaveBeenCalledWith(
      'desk-us-1',
      expect.objectContaining({
        universe: 'us_core_leaders',
        strategies: ['cross_sectional', 'defensive'],
        allocation_method: 'risk_parity',
      })
    )
  })

  it('PaperOMSPanel creates a paper account through the typed API client', async () => {
    mocks.createAccount.mockResolvedValue({
      ...mockAccountDetail.account,
      account_id: 'desk-cn-1',
      name: 'CN Paper Desk',
      market: 'cn',
    })
    render(<PaperOMSPanel catalog={mockCatalog} />)
    await screen.findByRole('button', { name: /启动熔断/ })

    fireEvent.change(screen.getByLabelText('账户编号'), { target: { value: 'desk-cn-1' } })
    fireEvent.change(screen.getByLabelText('账户名称'), { target: { value: 'CN Paper Desk' } })
    fireEvent.change(screen.getByLabelText('市场'), { target: { value: 'cn' } })
    fireEvent.change(screen.getByLabelText('初始资金'), { target: { value: '500000' } })
    fireEvent.click(screen.getByRole('button', { name: '新建账户' }))

    await waitFor(() =>
      expect(mocks.createAccount).toHaveBeenCalledWith({
        account_id: 'desk-cn-1',
        name: 'CN Paper Desk',
        initial_cash: 500000,
        market: 'cn',
      })
    )
  })

  it('PaperOMSPanel rejects an incomplete account form before calling the API', async () => {
    render(<PaperOMSPanel catalog={mockCatalog} />)
    await screen.findByRole('button', { name: /启动熔断/ })

    fireEvent.click(screen.getByRole('button', { name: '新建账户' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('请填写账户编号、账户名称和正数的初始资金。')
    expect(mocks.createAccount).not.toHaveBeenCalled()
  })

  it('PaperOMSPanel renders an empty state when no paper accounts exist', async () => {
    mocks.listAccounts.mockResolvedValue({ accounts: [] })
    render(<PaperOMSPanel catalog={mockCatalog} />)

    expect(await screen.findByText(/还没有模拟盘账户/)).toBeInTheDocument()
    expect(mocks.getAccountDetail).not.toHaveBeenCalled()
  })

  it('PaperOMSPanel explains the first account where the reader looks, and only before one exists', async () => {
    mocks.listAccounts.mockResolvedValue({ accounts: [] })
    const { unmount } = render(<PaperOMSPanel catalog={mockCatalog} />)

    const firstRun = await screen.findByTestId('paper-first-run')
    expect(firstRun).toHaveTextContent('先建一个模拟盘账户')
    expect(firstRun).toContainElement(screen.getByRole('button', { name: '新建账户' }))
    unmount()
    mocks.listAccounts.mockResolvedValue({ accounts: [mockAccountDetail.account] })

    render(<PaperOMSPanel catalog={mockCatalog} />)
    await screen.findByRole('button', { name: /启动熔断/ })
    expect(screen.queryByTestId('paper-first-run')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '新建账户' })).toBeInTheDocument()
  })

  it('PaperOMSPanel surfaces a ledger failure instead of rendering silently', async () => {
    mocks.listAccounts.mockRejectedValue(new Error('ledger locked'))
    render(<PaperOMSPanel catalog={mockCatalog} />)

    expect(await screen.findByRole('alert')).toHaveTextContent('ledger locked')
  })

  it('names a strategy button in Chinese when the catalog states a Chinese name', () => {
    const named: QuantCatalog = {
      ...mockCatalog,
      strategies: mockCatalog.strategies.map((s, i) =>
        i === 0 ? { ...s, name_zh: '横截面多因子', description_zh: '横截面多因子选股的说明。' } : s,
      ),
    }
    render(<MultiStrategyPanel catalog={named} />)
    expect(screen.getByRole('button', { name: '横截面多因子' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '横截面多因子' })).toHaveAttribute('title', '横截面多因子选股的说明。')
    // A strategy the catalog describes only in English keeps its English description.
    expect(screen.getByRole('button', { name: mockCatalog.strategies[1].name })).toHaveAttribute(
      'title',
      mockCatalog.strategies[1].description
    )
    expect(screen.queryByRole('button', { name: mockCatalog.strategies[0].name })).toBeNull()
    // A strategy the catalog names only in English keeps its English name.
    expect(screen.getByRole('button', { name: mockCatalog.strategies[1].name })).toBeInTheDocument()
  })

  it('PaperOMSPanel names a strategy in Chinese when the catalog states one', async () => {
    const named: QuantCatalog = {
      ...mockCatalog,
      strategies: mockCatalog.strategies.map((s, i) =>
        i === 0 ? { ...s, name_zh: '横截面多因子' } : s,
      ),
    }
    // The rebalance form and the mandate editor read the same name.
    render(<PaperOMSPanel catalog={named} />)
    await screen.findByRole('button', { name: /保存委托/ })
    expect(screen.getByRole('button', { name: '横截面多因子' })).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: '横截面多因子' })).toBeInTheDocument()
  })

  it('live-signal panels name the allocators in Chinese and never offer the static one', async () => {
    const withStatic: QuantCatalog = {
      ...mockCatalog,
      allocation_methods: [...mockCatalog.allocation_methods, 'static'],
    }
    const { unmount } = render(<MultiStrategyPanel catalog={withStatic} />)
    expect(screen.getByRole('option', { name: '风险平价' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: '反波动率加权' })).toBeInTheDocument()
    expect(screen.queryByRole('option', { name: 'inv_vol' })).toBeNull()
    expect(screen.queryByRole('option', { name: 'static' })).toBeNull()
    unmount()

    render(<PaperOMSPanel catalog={withStatic} />)
    await screen.findByRole('button', { name: /启动熔断/ })
    expect(screen.getAllByRole('option', { name: '风险平价' }).length).toBeGreaterThanOrEqual(1)
    expect(screen.queryByRole('option', { name: 'static' })).toBeNull()
  })

  it('PaperOMSPanel saves a mandate from the automation card and reloads the account', async () => {
    const stored = { ...mockAccountDetail, mandate: { ...mockMandate, enabled: false } }
    mocks.setMandate.mockResolvedValue({ account_id: 'desk-us-1', mandate: stored.mandate })
    // The account starts without a mandate; the reload after saving returns the stored one.
    mocks.getAccountDetail.mockResolvedValueOnce(mockAccountDetail).mockResolvedValue(stored)
    render(<PaperOMSPanel catalog={mockCatalog} />)
    await screen.findByRole('button', { name: /启动熔断/ })
    expect(screen.getByText('没有交易委托，每日循环不会动这个账户。')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('委托的股票池'), { target: { value: 'us_core_leaders' } })
    fireEvent.click(screen.getByLabelText('启用委托'))
    fireEvent.click(screen.getByRole('button', { name: /保存委托/ }))

    expect(await screen.findByText('委托已暂停，每日循环会跳过这个账户。')).toBeInTheDocument()
    expect(mocks.setMandate).toHaveBeenCalledWith('desk-us-1', { ...mockMandate, enabled: false })
    // The card hands the stored mandate back, and the panel reloads the account behind it.
    expect(mocks.getAccountDetail).toHaveBeenCalledTimes(2)
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('PaperOMSPanel keeps the account list fixed while a ledger write is in flight', async () => {
    const otherAccount: OMSAccount = {
      ...mockAccountDetail.account,
      account_id: 'desk-cn-1',
      name: 'CN Paper Desk',
      market: 'cn',
    }
    mocks.listAccounts.mockResolvedValue({ accounts: [mockAccountDetail.account, otherAccount] })
    let release!: (account: OMSAccount) => void
    mocks.setKillSwitch.mockReturnValueOnce(
      new Promise<OMSAccount>((resolve) => {
        release = resolve
      })
    )
    render(<PaperOMSPanel catalog={mockCatalog} />)
    await screen.findByRole('button', { name: /启动熔断/ })
    const otherDesk = screen.getByRole('button', { name: /CN Paper Desk/ })
    expect(otherDesk).toBeEnabled()

    fireEvent.click(screen.getByRole('button', { name: /启动熔断/ }))
    // The write reloads the account that was selected when it started, so switching
    // desks (or re-reading stale data) is held until it settles.
    expect(otherDesk).toBeDisabled()
    expect(screen.getByRole('button', { name: '刷新' })).toBeDisabled()

    release({ ...mockAccountDetail.account, kill_switch_active: true })
    await screen.findByRole('button', { name: /解除熔断/ })
    expect(otherDesk).toBeEnabled()
    expect(screen.getByRole('button', { name: '刷新' })).toBeEnabled()
  })

  it('FactorLabPanel groups PIT fundamental factors and discloses coverage and restatement caveats', async () => {
    const withFundamentals: QuantCatalog = {
      ...mockCatalog,
      factors: [
        ...mockCatalog.factors,
        {
          name: 'value_ep_ttm',
          family: 'value',
          min_bars: 1,
          description: 'Earnings yield (PIT trailing 12-month parent net profit / total market cap)',
          requires_fundamentals: true,
        },
        {
          name: 'quality_roe_ttm',
          family: 'quality',
          min_bars: 1,
          description: 'PIT trailing 12-month return on equity',
          requires_fundamentals: true,
        },
      ],
    }
    mocks.evaluateFactors.mockResolvedValueOnce({
      ...mockFactorRes,
      data_meta: {
        ...mockFactorRes.data_meta,
        market: 'cn',
        fundamentals: {
          enabled: true,
          pit_lag_days: 1,
          loaded_symbols: ['600519', '000858'],
          failed_symbols: [],
          market_caps_symbols: ['600519', '000858'],
          fields: ['ni_ttm', 'book_equity', 'roe_ttm'],
          restated_records_count: 12,
          restatement_caveat:
            'Eastmoney financial indicators reflect latest-reported values per period; historical restatements between notice_date and update_date are not versioned.',
        },
      },
      tearsheets: {
        value_ep_ttm: {
          ...mockFactorRes.tearsheets.momentum_6_1,
          factor_name: 'value_ep_ttm',
          mean_coverage: 0.9,
        },
      },
      correlation_matrix: { value_ep_ttm: { value_ep_ttm: 1 } },
    })

    render(<FactorLabPanel catalog={withFundamentals} />)
    expect(screen.getByText('量价因子')).toBeInTheDocument()
    expect(screen.getByText('基本面(A 股时点数据)')).toBeInTheDocument()

    // A factor the catalog names in Chinese reads so, with its description; one it does not keeps its key.
    const named = {
      ...withFundamentals,
      factors: withFundamentals.factors.map((f) =>
        f.name === 'momentum_6_1'
          ? { ...f, name_zh: '6 月动量(跳过近 1 月)', description_zh: '过去 6 个月的累计收益，去掉近 1 个月。' }
          : f,
      ),
    }
    cleanup()
    render(<FactorLabPanel catalog={named} />)
    expect(screen.getByRole('button', { name: '6 月动量(跳过近 1 月)' }).getAttribute('title')).toBe(
      '过去 6 个月的累计收益，去掉近 1 个月。',
    )
    expect(screen.queryByRole('button', { name: 'momentum_6_1' })).toBeNull()
    expect(screen.getByRole('button', { name: 'low_volatility_60d' }).getAttribute('title')).toBe(
      withFundamentals.factors.find((f) => f.name === 'low_volatility_60d')?.description,
    )

    // Initial selection sticks to price-volume factors until a fundamental chip is clicked
    const epChip = screen.getByRole('button', { name: 'value_ep_ttm' })
    expect(epChip).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(epChip)
    expect(epChip).toHaveAttribute('aria-pressed', 'true')

    fireEvent.click(screen.getByRole('button', { name: '开始检验' }))

    expect(await screen.findByText(/PIT lag: notice_date \+ 1d/i)).toBeInTheDocument()
    expect(screen.getByText(/latest-reported values per period/i)).toBeInTheDocument()
    expect(screen.getByText('90.0%')).toBeInTheDocument()
    // The result's table reads each factor the same way and names its columns in Chinese.
    mocks.evaluateFactors.mockResolvedValueOnce({
      ...mockFactorRes,
      tearsheets: {
        value_ep_ttm: { ...mockFactorRes.tearsheets.momentum_6_1, factor_name: 'value_ep_ttm' },
      },
    })
    cleanup()
    render(
      <FactorLabPanel
        catalog={{
          ...withFundamentals,
          factors: withFundamentals.factors.map((f) =>
            f.name === 'value_ep_ttm' ? { ...f, name_zh: '市盈率的倒数(TTM)' } : f,
          ),
        }}
      />
    )
    fireEvent.click(screen.getByRole('button', { name: '开始检验' }))
    // Two tables name a column 因子 once the correlation matrix reads its names the same way.
    await waitFor(() => expect(screen.getAllByRole('columnheader', { name: '因子' })).toHaveLength(2))
    for (const name of ['覆盖率', '周期', 'Rank IC', 'ICIR', '多空价差', '单调性']) {
      expect(screen.getByRole('columnheader', { name })).toBeInTheDocument()
    }
    // The correlation matrix names the factor and its corner the same way.
    expect(screen.getAllByRole('columnheader', { name: 'momentum_6_1' })).toHaveLength(1)
    expect(screen.getAllByRole('row', { name: /^low_volatility_60d/ })).toHaveLength(1)
    expect(screen.queryByRole('columnheader', { name: 'Series' })).toBeNull()
    expect(screen.queryByText('value_ep_ttm')).toBeNull()
    expect(screen.getByRole('cell', { name: '市盈率的倒数(TTM)' })).toBeInTheDocument()
    for (const name of ['NW t 值', '命中率', '1 日自相关']) {
      expect(screen.getByRole('columnheader', { name })).toBeInTheDocument()
    }
    expect(screen.getByText('4 只股票')).toBeInTheDocument()
    expect(screen.getByText('252 根 bar')).toBeInTheDocument()
    expect(screen.getByText('因子间 Spearman 相关(冗余)')).toBeInTheDocument()
  })
})

describe('PaperOMSPanel research links', () => {
  it('links each held stock to its research report and its single-stock backtest', async () => {
    render(<PaperOMSPanel catalog={mockCatalog} />)

    const cell = await screen.findByRole('cell', { name: '研究 AAPL' })
    const [report, backtest] = within(cell).getAllByRole('link')
    expect(report).toHaveAttribute('href', '/?symbols=AAPL')
    expect(backtest).toHaveAttribute('href', '/backtest?symbol=AAPL')
  })
})
