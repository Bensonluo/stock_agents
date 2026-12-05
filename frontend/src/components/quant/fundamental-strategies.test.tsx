// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  QUANT_API,
  defaultStrategyIds,
  type OMSAccount,
  type OMSAccountDetail,
  type QuantBacktestResponse,
  type QuantCatalog,
  type QuantIndexUniverseSpec,
  type QuantMembershipMeta,
  type WalkForwardResponse,
} from '@/lib/quant-api'
import type { ProviderBackoffRow } from '@/lib/provider-backoff'
import { formFromMandate } from './automation-format'
import { MultiStrategyPanel } from './MultiStrategyPanel'
import { PaperOMSPanel } from './PaperOMSPanel'
import { WalkForwardPanel } from './WalkForwardPanel'

const CATALOG: QuantCatalog = {
  factors: [],
  strategies: [
    {
      id: 'cross_sectional',
      name: 'Cross-Sectional Multi-Factor',
      family: 'cross_sectional',
      description: 'Price-volume alpha.',
      requires_fundamentals: false,
    },
    {
      id: 'defensive',
      name: 'Defensive Risk Parity / HRP',
      family: 'defensive',
      description: 'Defensive sizing.',
      requires_fundamentals: false,
    },
    {
      id: 'fundamental_value_quality',
      name: 'Fundamental Value & Quality (CN PIT)',
      family: 'fundamental',
      description: 'CN PIT Value + Quality.',
      requires_fundamentals: true,
    },
    {
      id: 'quality_value_momentum',
      name: 'Quality-Value-Momentum Blend (CN PIT)',
      family: 'fundamental',
      description: 'CN PIT QVM.',
      requires_fundamentals: true,
    },
  ],
  allocation_methods: ['equal', 'inv_vol', 'risk_parity', 'hrp', 'static'],
  universes: {
    cn_csi300_leaders: {
      id: 'cn_csi300_leaders',
      name: 'China A-Share CSI 300 Sector Leaders',
      market: 'cn',
      description: '10 CN leaders.',
      benchmark: '000001.SS',
      symbols: ['600519', '600036'],
      sectors: { '600519': 'Consumer Staples', '600036': 'Financials' },
    },
  },
}

const BACKTEST_RESPONSE: QuantBacktestResponse = {
  data_meta: {
    universe: 'cn_csi300_leaders',
    market: 'cn',
    period: '2y',
    bars: 240,
    start: '2024-01-02',
    end: '2025-01-02',
    loaded_symbols: ['600519', '600036'],
    failed_symbols: [],
    benchmark: '000001.SS',
    data_sha256: 'abc123',
    fundamentals: {
      enabled: true,
      pit_lag_days: 1,
      loaded_symbols: ['600519', '600036'],
      failed_symbols: [],
      market_caps_symbols: ['600519', '600036'],
      fields: ['ni_ttm', 'book_equity'],
      restated_records_count: 0,
      restatement_caveat: 'Eastmoney restatement caveat.',
    },
  },
  equity_curve: [
    { date: '2024-01-02', equity: 1_000_000, cash: 0, return: 0, drawdown: 0, turnover: 0 },
    { date: '2025-01-02', equity: 1_120_000, cash: 0, return: 0.01, drawdown: 0, turnover: 0.1 },
  ],
  metrics: { total_return: 0.12, cagr: 0.12, sharpe: 1.2, sortino: 1.5, max_drawdown: -0.05 },
  cost_attribution: {
    total_trades_sides: 4,
    total_traded_notional: 500_000,
    total_commission_and_tax: 250,
    total_slippage_cost: 100,
    total_impact_cost: 50,
    total_friction: 400,
    friction_bps_of_initial_equity: 4,
    avg_friction_bps_per_side: 8,
  },
  sleeve_attribution: {
    sleeves: {
      fundamental_value_quality: {
        avg_weight: 0.4,
        annualized_return: 0.14,
        annualized_volatility: 0.12,
        sharpe: 1.15,
        cumulative_return_contribution: 0.05,
      },
    },
    diversification_ratio: 1.28,
    portfolio_annualized_volatility: 0.11,
    correlation_matrix: {},
  },
  sleeve_weights_history: [],
  latest_weights: { '600519': 0.5, '600036': 0.5 },
  trades: [],
  trades_total: 0,
  blocked_orders: [],
  blocked_orders_total: 0,
  manifest: {},
}

const WALKFORWARD_RESPONSE: WalkForwardResponse = {
  data_meta: {
    ...BACKTEST_RESPONSE.data_meta,
    fundamentals: {
      enabled: true,
      pit_lag_days: 1,
      loaded_symbols: [],
      failed_symbols: ['AAPL'],
      market_caps_symbols: [],
      fields: [],
      restated_records_count: 0,
      restatement_caveat: 'Eastmoney restatement caveat.',
    },
  },
  folds: [
    {
      fold: 0,
      train_start: '2024-01-02',
      train_end: '2024-08-30',
      test_start: '2024-09-09',
      test_end: '2024-11-29',
      purge_bars: 5,
      selected_candidate: 'multi_fundamental_risk_parity',
      train_sharpe: 1.1,
      test_sharpe: 0.9,
      test_return: 0.04,
    },
  ],
  oos_equity: [{ date: '2024-09-09', equity: 1_000_000, return: 0 }],
  oos_metrics: { total_return: 0.04, sharpe: 0.9 },
  configs_tested: 3,
  trial_sharpes: [1.1, 0.8, 0.6],
  deflated_sharpe: null,
  is_vs_oos_degradation: 0.82,
}

const CSI300: QuantIndexUniverseSpec = {
  id: 'cn_csi300_index',
  name: 'China A-Share CSI 300 Index Members',
  market: 'cn',
  description: 'The published members of the CSI 300.',
  benchmark: '000001.SS',
  index_code: '000300',
  point_in_time: false,
  caveat: 'Latest published index membership, not point-in-time.',
}

const MEMBERSHIP: QuantMembershipMeta = {
  universe: 'cn_csi300_index',
  index_code: '000300',
  source: 'csindex-cons-file',
  as_of: '2026-11-28',
  point_in_time: false,
  members: 300,
  fetched_at: '2026-12-04T20:07:00+00:00',
  cache_age_hours: 0.1,
  members_stale: false,
  stale_reason: null,
  sector_source: 'shenwan_level1',
  sector_fetched_at: '2026-12-04T20:07:01+00:00',
  sector_coverage: 1.0,
  sector_count: 26,
  sector_collisions: 0,
  industries_answered: 31,
  sectors_stale: false,
  sector_stale_reason: null,
  caveat: CSI300.caveat,
}

// One leg the provider back-off paused, with this rebalance's share of its skips.
const BACKOFF_ROW: ProviderBackoffRow = {
  state: 'paused',
  paused_until: '2026-12-05T08:04:00+08:00',
  cooldown_seconds: 300,
  consecutive_failures: 3,
  escalations: 0,
  skipped: 234,
}
const BACKOFF = { 'yfinance-hist': BACKOFF_ROW }

const AFTER_SALES = afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

// The CN paper desk and the endpoints the OMS panel reads when it opens.
function stubCnPaperDesk(): OMSAccount {
  const account: OMSAccount = {
    account_id: 'cn-paper',
    name: 'CN Paper Desk',
    market: 'cn',
    initial_cash: 1_000_000,
    cash: 1_000_000,
    equity: 1_000_000,
    peak_equity: 1_000_000,
    drawdown: 0,
    kill_switch_active: false,
    positions: [],
  }
  const detail: OMSAccountDetail = {
    account,
    orders: [],
    fills: [],
    nav_history: [],
    mandate: null,
    corporate_actions: [],
  }

  vi.spyOn(QUANT_API, 'listAccounts').mockResolvedValue({ accounts: [account] })
  vi.spyOn(QUANT_API, 'getAccountDetail').mockResolvedValue(detail)
  vi.spyOn(QUANT_API, 'getCycleStatus').mockResolvedValue({
    running: false,
    last_run_at: null,
    last_result: null,
    scheduler: {
      enabled: false,
      time: '16:15',
      next_run_at: null,
    },
  })
  vi.spyOn(QUANT_API, 'getCycleHistory').mockResolvedValue({ runs: [], count: 0, limit: 20 })
  vi.spyOn(QUANT_API, 'getAccountPerformance').mockResolvedValue({
    account_id: 'cn-paper',
    market: 'cn',
    portfolio_metrics: {
      observations: 0,
      start_date: null,
      end_date: null,
      periods_per_year: 252,
      initial_cash: 1_000_000,
      current_equity: 1_000_000,
      peak_equity: 1_000_000,
      current_drawdown: 0,
      total_return: 0,
      period_return: null,
      cagr: null,
      volatility_annualized: null,
      sharpe: null,
      sortino: null,
      calmar: null,
      max_drawdown: 0,
      cvar_95_daily: null,
      win_day_rate: null,
      best_day: null,
      worst_day: null,
    },
    pnl_bridge: {
      initial_cash: 1_000_000,
      current_equity: 1_000_000,
      total_pnl: 0,
      total_return: 0,
      realized_trading_pnl: 0,
      unrealized_pnl: 0,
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
      corporate_actions_count: 0,
    },
    symbol_attribution: { items: [], total_symbols: 0, omitted_symbols: 0 },
    benchmark_comparison: {
      status: 'insufficient_overlap',
      benchmark_ticker: '000001.SS',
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
    equity_curve: [],
    ledger_history: {
      rows_limit: 1000,
      complete: true,
      truncated_tables: [],
    },
  })
  return account
}

describe('fundamental strategy defaults and UI wiring', () => {
  it('excludes fundamental-only sleeves from defaults unless all sleeves require fundamentals', () => {
    expect(defaultStrategyIds(CATALOG.strategies)).toEqual(['cross_sectional', 'defensive'])
    expect(formFromMandate(null, CATALOG).strategies).toEqual(['cross_sectional', 'defensive'])

    const onlyFundamental = CATALOG.strategies.filter((s) => s.requires_fundamentals)
    expect(defaultStrategyIds(onlyFundamental)).toEqual([
      'fundamental_value_quality',
      'quality_value_momentum',
    ])
  })

  it('MultiStrategyPanel defaults to price-only sleeves, allows opting in CN PIT sleeves, and shows fundamentals metadata', async () => {
    const runSpy = vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue(BACKTEST_RESPONSE)

    render(<MultiStrategyPanel catalog={CATALOG} />)

    const fundBtn = screen.getByRole('button', { name: 'Fundamental Value & Quality (CN PIT)' })
    expect(fundBtn).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByRole('button', { name: 'Cross-Sectional Multi-Factor' })).toHaveAttribute(
      'aria-pressed',
      'true'
    )

    fireEvent.click(fundBtn)
    expect(fundBtn).toHaveAttribute('aria-pressed', 'true')

    fireEvent.click(screen.getByRole('button', { name: /run portfolio backtest/i }))

    await waitFor(() => expect(runSpy).toHaveBeenCalledTimes(1))
    expect(runSpy.mock.calls[0]?.[0].strategies).toEqual([
      'cross_sectional',
      'defensive',
      'fundamental_value_quality',
    ])
    expect(await screen.findByText(/CN Point-in-Time Fundamentals/i)).toBeInTheDocument()
    expect(screen.getByText(/Eastmoney restatement caveat/i)).toBeInTheDocument()
  })

  it('WalkForwardPanel offers multi_fundamental_risk_parity and discloses zero-filing coverage honestly', async () => {
    const wfSpy = vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue(WALKFORWARD_RESPONSE)

    render(<WalkForwardPanel catalog={CATALOG} />)

    const compositeBtn = screen.getByRole('button', {
      name: 'Multi-Strategy + Fundamental (CN PIT, RP)',
    })
    expect(compositeBtn).toHaveAttribute('aria-pressed', 'false')

    fireEvent.click(compositeBtn)
    fireEvent.click(screen.getByRole('button', { name: /run purged walk-forward/i }))

    await waitFor(() => expect(wfSpy).toHaveBeenCalledTimes(1))
    expect(wfSpy.mock.calls[0]?.[0].candidates).toContain('multi_fundamental_risk_parity')
    expect(
      await screen.findByText(/No CN fundamental filings matched the active universe/i)
    ).toBeInTheDocument()
  })

  it('PaperOMSPanel lets operators opt into fundamental sleeves and surfaces inactive_sleeves', async () => {
    const account = stubCnPaperDesk()
    const rebSpy = vi.spyOn(QUANT_API, 'rebalanceAccount').mockResolvedValue({
      rebalance_id: 'reb-cn-1',
      account,
      target_weights: { '600519': 0.5 },
      planned_orders: [],
      fills: [],
      rejected: [],
      nav_snapshot: {
        account_id: 'cn-paper',
        as_of: '2026-12-04',
        equity: 1_000_000,
        cash: 1_000_000,
        market_value: 0,
        drawdown: 0,
        daily_return: null,
        positions_count: 0,
        turnover: 0,
      },
      signal_meta: {
        inactive_sleeves: { fundamental_value_quality: 'missing_fundamentals' },
      },
    })

    render(<PaperOMSPanel catalog={CATALOG} />)

    const fundBtn = await screen.findByRole('button', {
      name: 'Fundamental Value & Quality (CN PIT)',
    })
    expect(fundBtn).toHaveAttribute('aria-pressed', 'false')

    fireEvent.click(fundBtn)
    fireEvent.click(screen.getByRole('button', { name: /execute signal rebalance/i }))

    await waitFor(() => expect(rebSpy).toHaveBeenCalledTimes(1))
    expect(rebSpy.mock.calls[0]?.[1].strategies).toEqual([
      'cross_sectional',
      'defensive',
      'fundamental_value_quality',
    ])
    expect(
      await screen.findByText(
        /Inactive sleeves \(held in cash\): fundamental_value_quality \(missing_fundamentals\)/i
      )
    ).toBeInTheDocument()
  })

  it('WalkForwardPanel states the membership of a run on an index universe', async () => {
    vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue({
      ...WALKFORWARD_RESPONSE,
      data_meta: { ...WALKFORWARD_RESPONSE.data_meta, membership: MEMBERSHIP },
    })
    render(<WalkForwardPanel catalog={CATALOG} />)

    fireEvent.click(screen.getByRole('button', { name: /run purged walk-forward/i }))

    const note = await screen.findByRole('note', { name: /index membership/i })
    expect(note.textContent).toContain('300 members')
    expect(note.textContent).toContain('list dated 2026-11-28')
  })

  it('PaperOMSPanel rebalances on a picked index universe and then states its membership', async () => {
    const account = stubCnPaperDesk()
    const rebSpy = vi.spyOn(QUANT_API, 'rebalanceAccount').mockResolvedValue({
      rebalance_id: 'reb-cn-2',
      account,
      target_weights: {},
      planned_orders: [],
      fills: [],
      rejected: [],
      nav_snapshot: {
        account_id: 'cn-paper',
        as_of: '2026-12-04',
        equity: 1_000_000,
        cash: 1_000_000,
        market_value: 0,
        drawdown: 0,
        daily_return: null,
        positions_count: 0,
        turnover: 0,
      },
      signal_meta: { data_meta: { ...BACKTEST_RESPONSE.data_meta, membership: MEMBERSHIP } },
    })
    render(<PaperOMSPanel catalog={{ ...CATALOG, index_universes: { cn_csi300_index: CSI300 } }} />)
    await screen.findByRole('button', { name: /execute signal rebalance/i })
    // Its neighbours in this form keep a tighter label gap than the research panels do.
    expect(screen.getByLabelText('Signal Universe').parentElement?.className).toBe('space-y-1')

    fireEvent.change(screen.getByLabelText('Signal Universe'), { target: { value: 'cn_csi300_index' } })
    fireEvent.click(screen.getByRole('button', { name: /execute signal rebalance/i }))

    await waitFor(() => expect(rebSpy).toHaveBeenCalledTimes(1))
    expect(rebSpy.mock.calls[0]?.[1]).toMatchObject({ universe: 'cn_csi300_index' })
    const note = await screen.findByRole('note', { name: /index membership/i })
    expect(note.textContent).toContain('300 members')
  })

  it('PaperOMSPanel states what the back-off skipped during a rebalance', async () => {
    const account = stubCnPaperDesk()
    vi.spyOn(QUANT_API, 'rebalanceAccount').mockResolvedValue({
      rebalance_id: 'reb-cn-3',
      account,
      target_weights: {},
      planned_orders: [],
      fills: [],
      rejected: [],
      nav_snapshot: {
        account_id: 'cn-paper',
        as_of: '2026-12-04',
        equity: 1_000_000,
        cash: 1_000_000,
        market_value: 0,
        drawdown: 0,
        daily_return: null,
        positions_count: 0,
        turnover: 0,
      },
      signal_meta: { data_meta: { ...BACKTEST_RESPONSE.data_meta, provider_backoff: BACKOFF } },
    })
    render(<PaperOMSPanel catalog={CATALOG} />)

    fireEvent.click(await screen.findByRole('button', { name: /execute signal rebalance/i }))

    const note = await screen.findByRole('note', { name: /provider back-off/i })
    expect(note.textContent).toContain('234 attempts skipped by this load · 1 leg held when it ended')
    expect(note.textContent).toContain('yfinance-hist: 234 attempts skipped · paused when the load ended')
  })
})
