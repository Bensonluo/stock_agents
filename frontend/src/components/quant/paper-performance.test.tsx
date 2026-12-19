// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { PaperPerformanceResponse } from '@/lib/quant-api'

const mocks = vi.hoisted(() => ({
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

import { PaperPerformanceCard } from './PaperPerformanceCard'

const samplePerf: PaperPerformanceResponse = {
  account_id: 'desk-us-1',
  market: 'us',
  portfolio_metrics: {
    observations: 25,
    start_date: '2026-11-01',
    end_date: '2026-12-03',
    periods_per_year: 252,
    initial_cash: 1000000,
    current_equity: 1042500,
    peak_equity: 1050000,
    current_drawdown: 0.0071,
    total_return: 0.0425,
    period_return: 0.0425,
    cagr: 0.512,
    volatility_annualized: 0.118,
    sharpe: 1.85,
    sortino: 2.41,
    calmar: 8.5,
    max_drawdown: 0.0215,
    cvar_95_daily: -0.011,
    var_95_daily: -0.006,
    win_day_rate: 0.625,
    best_day: 0.016,
    worst_day: -0.009,
    monte_carlo: { sims: 1000, max_drawdown_median: 0.011, max_drawdown_p95: 0.017, run_max_drawdown_share: 0.8 },
    tail_ratio: 1.37,
    sharpe_band: { samples: 1000, p5: 0.9, median: 1.8, p95: 2.6 },
    stability: 0.9,
    sharpe_above_zero_prob: 0.995,
    skew: -0.42,
    kurtosis: 3.1,
    risk_adjusted: { autocorr_penalty: 1.05, smart_sharpe: 0.84, smart_sortino: 1.1, omega_ratio: 1.37, kelly_fraction: 0.37, common_sense_ratio: 1.86 },
    omega_curve: { run: [[0, 1.4], [0.025, 1.1]], benchmark: null },
    rolling_windows: {
      rolling_windows_63: 200,
      rolling_positive_share_63: 0.61,
      rolling_windows_252: null,
      rolling_positive_share_252: null,
      rolling_extremes: {
        '63': { best: 0.1205, best_end: '2024-06-28', worst: -0.0801, worst_end: '2024-08-30' },
        '252': null,
      },
    },
    longest_underwater_bars: 12,
    ulcer_index: 0.0312,
    martin_ratio: null,
    recovery_factor: 1.95,
    gain_to_pain_ratio: 1.37,
    win_periods: { D: { wins: 10, periods: 16, benchmark: null } },
  },
  benchmark_comparison: {
    status: 'ok',
    benchmark_ticker: '^GSPC',
    benchmark_source: 'mandate_universe',
    benchmark_unavailable: false,
    overlap_observations: 24,
    periods_per_year: 252,
    sample_warning: null,
    portfolio_period_return: 0.0425,
    benchmark_period_return: 0.021,
    cumulative_active_return: 0.0215,
    annualized_active_return: 0.225,
    tracking_error: 0.064,
    information_ratio: 1.38,
    beta: 0.78,
    alpha_annualized: 0.112,
    correlation: 0.84,
    r_squared: 0.71,
    upside_capture: 1.124,
    downside_capture: 0.742,
    capture_ratio: 1.51,
    batting_average: 0.583,
    benchmark_max_drawdown: 0.038,
    drawdown_reduction: 0.0165,
    benchmark_rolling_windows: {
      rolling_windows_63: 180,
      rolling_positive_share_63: 0.54,
      rolling_windows_252: null,
      rolling_positive_share_252: null,
      rolling_extremes: { '63': null, '252': null },
    },
  },
  pnl_bridge: {
    initial_cash: 1000000,
    current_equity: 1042500,
    total_pnl: 42500,
    total_return: 0.0425,
    realized_trading_pnl: 18400,
    unrealized_pnl: 22900,
    dividend_income: 1200,
    split_cash_pnl: 0,
    reconciliation_residual: 0,
  },
  cost_attribution: {
    total_trades_sides: 14,
    total_traded_notional: 640000,
    total_commission_and_tax: 420,
    total_slippage_cost: 320,
    total_impact_cost: 85,
    total_friction: 825,
    friction_bps_of_initial_equity: 8.3,
    avg_friction_bps_per_side: 12.9,
  },
  execution_activity: {
    rebalance_count: 3,
    fills_count: 14,
    orders_total: 15,
    orders_rejected: 1,
    rejection_rate: 0.0667,
    total_turnover: 0.62,
    avg_rebalance_turnover: 0.2067,
    annualized_turnover: 6.51,
    corporate_actions_count: 2,
  },
  symbol_attribution: {
    items: [
      {
        symbol: 'NVDA',
        status: 'open',
        current_shares: 250,
        current_weight: 0.24,
        realized_pnl: 10000,
        unrealized_pnl: 22900,
        dividend_income: 1200,
        split_cash_pnl: 0,
        net_pnl: 34100,
        return_contribution: 0.0341,
        friction_paid: 410,
        traded_notional: 320000,
        fills_count: 6,
      },
      {
        symbol: 'MSFT',
        status: 'closed',
        current_shares: 0,
        current_weight: 0,
        realized_pnl: 8400,
        unrealized_pnl: 0,
        dividend_income: 0,
        split_cash_pnl: 0,
        net_pnl: 8400,
        return_contribution: 0.0084,
        friction_paid: 415,
        traded_notional: 320000,
        fills_count: 8,
      },
    ],
    total_symbols: 5,
    omitted_symbols: 3,
  },
  equity_curve: [
    { date: '2026-11-01', equity: 1000000, drawdown: 0, daily_return: null, benchmark: 1000000, active_return: 0 },
    { date: '2026-12-03', equity: 1042500, drawdown: -0.0071, daily_return: 0.004, benchmark: 1021000, active_return: 0.0215 },
  ],
  ledger_history: { rows_limit: 5000, complete: true, truncated_tables: [] },
}

describe('PaperPerformanceCard', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.getAccountPerformance.mockResolvedValue(samplePerf)
  })

  it('renders benchmark-relative KPIs, P&L reconciliation bridge, friction, and bounded symbol attribution', async () => {
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="25:14:2:1042500" />)

    expect(await screen.findByText('Benchmark: ^GSPC')).toBeInTheDocument()
    expect(screen.getByText('+4.25%')).toBeInTheDocument()
    expect(screen.getByText('+2.15%')).toBeInTheDocument()
    expect(screen.getByText('1.38')).toBeInTheDocument()
    expect(screen.getByText('112.4%')).toBeInTheDocument()
    expect(screen.getByText('74.2%')).toBeInTheDocument()
    expect(screen.getByText('8.3 bps')).toBeInTheDocument()

    // P&L bridge and friction decomposition
    expect(screen.getByText('+42,500.00')).toBeInTheDocument()
    expect(screen.getByText('+18,400.00')).toBeInTheDocument()
    expect(screen.getByText(/Embedded Friction: 825.00/)).toBeInTheDocument()

    // Bounded symbol attribution table shows open/closed badges and omitted count
    expect(screen.getByText(/top 2 of 5, 3 omitted/)).toBeInTheDocument()
    // The loading placeholder is replaced once analytics arrive.
    expect(screen.queryByText('Loading performance analytics…')).toBeNull()
    // Complete ledger reads render no truncation notice.
    expect(screen.queryByText(/reached the cap/)).toBeNull()
    expect(screen.getByText('NVDA')).toBeInTheDocument()
    expect(screen.getByText('MSFT')).toBeInTheDocument()
    expect(screen.getByText('open')).toBeInTheDocument()
    expect(screen.getByText('closed')).toBeInTheDocument()
  })

  it('states the drawdowns of the shuffled paths beside the equity curve', async () => {
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="25:14:2:1042500" />)

    expect(await screen.findByText('Shuffled Max Drawdown (95th)')).toBeInTheDocument()
    const region = screen.getByRole('region', { name: /打乱顺序模拟/ })
    expect(region.textContent).toContain('Shuffled Max Drawdown1.10%')
    expect(region.textContent).toContain('Shuffled Max Drawdown (95th)1.70%')
    expect(region.textContent).toContain("Shuffled Paths Drawing This Run's80.00%")
  })

  it('states how firmly the account Sharpe is read', async () => {
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)

    const region = await screen.findByRole('region', { name: /夏普比率的把握/ })
    expect(region.textContent).toContain('Sharpe 95% Band0.90 – 2.60')
    expect(region.textContent).toContain('Prob. Sharpe > 099.5%')
    expect(region.textContent).toContain('Skew-0.42')
    expect(region.textContent).toContain('Kurtosis (excess)3.10')
    expect(region.textContent).toContain('Stability0.90')
    expect(region.textContent).toContain('Tail Ratio 95/51.37x')
    expect(region.textContent).toContain('VaR 95% (Daily)-0.60%')
    expect(region.textContent).toContain('CVaR 95% (Daily)-1.10%')
  })

  it('shows no Sharpe confidence section when the account states none', async () => {
    const { portfolio_metrics, ...rest } = samplePerf
    const { tail_ratio, sharpe_band, stability, sharpe_above_zero_prob, ...metrics } = portfolio_metrics
    mocks.getAccountPerformance.mockResolvedValue({ ...rest, portfolio_metrics: metrics })
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)

    await screen.findByText('Benchmark: ^GSPC')
    expect(screen.queryByRole('region', { name: /夏普比率的把握/ })).toBeNull()
  })

  it('states the winning periods of the account curve', async () => {
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)

    const table = await screen.findByRole('table', { name: 'Winning Period' })
    expect(within(table).getAllByRole('row')[1].textContent).toBe('Day62.5% (10 of 16)')
  })

  it('states the risk-adjusted readings of the account curve', async () => {
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)

    const region = await screen.findByRole('region', { name: /风险调整读数/ })
    expect(region.textContent).toContain('Autocorr Penalty1.05x')
    expect(region.textContent).toContain('Smart Sharpe0.84')
    expect(region.textContent).toContain('Smart Sortino1.10')
    expect(region.textContent).toContain('Omega1.37x')
    expect(region.textContent).toContain('Kelly Fraction37.0%')
    expect(region.textContent).toContain('Common Sense Ratio1.86x')
  })

  it('states the rolling windows of the account curve', async () => {
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)

    const region = await screen.findByRole('region', { name: /滚动窗口 · 账户曲线/ })
    expect(region.textContent).toContain('Positive 3M Windows61.0% of 200')
    expect(region.textContent).toContain('Best 3M Window+12.05% (2024-06-28)')
    expect(region.textContent).not.toContain('Positive 1Y Windows')
  })

  it('states the rolling windows of the benchmark beside the account curve', async () => {
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)

    const region = (await screen.findAllByRole('region', { name: /滚动窗口/ })).pop()!
    expect(region.textContent).toContain('Benchmark Positive 3M Windows54.0% of 180')
    expect(region.textContent).not.toContain('Benchmark Positive 1Y Windows')
  })

  it('shows no benchmark rolling-window group when the account states none', async () => {
    const { benchmark_comparison, ...rest } = samplePerf
    mocks.getAccountPerformance.mockResolvedValue({
      ...rest,
      benchmark_comparison: { ...benchmark_comparison, benchmark_rolling_windows: null },
    })
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)

    await screen.findByRole('region', { name: /滚动窗口 · 账户曲线/ })
    expect(screen.queryByRole('region', { name: /滚动窗口 · 基准曲线/ })).toBeNull()
  })

  it('draws the Omega curve of the account curve and says so when there is none', async () => {
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)
    const heading = await screen.findByRole('heading', { name: 'Omega Curve · 账户曲线' })
    expect(heading.parentElement?.textContent).not.toContain('基准')
    cleanup()

    const { portfolio_metrics, ...rest } = samplePerf
    const { omega_curve, ...metrics } = portfolio_metrics
    mocks.getAccountPerformance.mockResolvedValue({ ...rest, portfolio_metrics: metrics })
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)
    await screen.findByText('Benchmark: ^GSPC')
    expect(screen.queryByRole('heading', { name: 'Omega Curve · 账户曲线' })).toBeNull()
  })

  it('shows no risk-adjusted section when the account states none', async () => {
    const { portfolio_metrics, ...rest } = samplePerf
    const { risk_adjusted, ...metrics } = portfolio_metrics
    mocks.getAccountPerformance.mockResolvedValue({ ...rest, portfolio_metrics: metrics })
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)

    await screen.findByText('Benchmark: ^GSPC')
    expect(screen.queryByRole('region', { name: /风险调整读数/ })).toBeNull()
  })

  it('states the drawdown readings of the account curve', async () => {
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)

    const region = await screen.findByRole('region', { name: /回撤读数/ })
    expect(region.textContent).toContain('Longest Underwater12 bars')
    expect(region.textContent).toContain('Ulcer Index3.12%')
    expect(region.textContent).toContain('Martin—')
    expect(region.textContent).toContain('Recovery Factor1.95')
  })

  it('shows no drawdown reading section when the account states none', async () => {
    const { portfolio_metrics, ...rest } = samplePerf
    const {
      tail_ratio,
      sharpe_band,
      stability,
      sharpe_above_zero_prob,
      longest_underwater_bars,
      ulcer_index,
      martin_ratio,
      recovery_factor,
      gain_to_pain_ratio,
      ...metrics
    } = portfolio_metrics
    mocks.getAccountPerformance.mockResolvedValue({ ...rest, portfolio_metrics: metrics })
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)

    await screen.findByText('Benchmark: ^GSPC')
    expect(screen.queryByRole('region', { name: /回撤读数/ })).toBeNull()
  })

  it('shows no shuffled-path section when the account states no reading', async () => {
    const { portfolio_metrics, ...rest } = samplePerf
    const { monte_carlo, ...metrics } = portfolio_metrics
    mocks.getAccountPerformance.mockResolvedValue({ ...rest, portfolio_metrics: metrics })
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)

    await screen.findByText('曲线不足 126 根 bar,不画滚动夏普比率')
    expect(screen.getByText('曲线不足 126 根 bar,不画滚动波动率').tagName).toBe('P')
    expect(screen.queryByRole('region', { name: /打乱顺序模拟/ })).toBeNull()
  })

  it('says so when the account curve is short for a rolling Sharpe', async () => {
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)
    expect(
      (await screen.findByText('曲线不足 126 根 bar,不画滚动夏普比率')).tagName,
    ).toBe('P')
  })

  it('says so when the account curve is short for a rolling beta against the benchmark', async () => {
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)
    const note = await screen.findByText('与基准共享的 bar 不足 126 根,不画账户曲线的滚动 beta')
    expect(note.tagName).toBe('P')
  })

  it('refetches with the selected benchmark override when the operator switches benchmarks', async () => {
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)
    await screen.findByText('Benchmark: ^GSPC')

    fireEvent.change(screen.getByLabelText('Comparison Benchmark'), {
      target: { value: '000001.SS' },
    })

    await waitFor(() =>
      expect(mocks.getAccountPerformance).toHaveBeenLastCalledWith('desk-us-1', {
        benchmark: '000001.SS',
        top_symbols: 20,
      })
    )
  })

  it('degrades gracefully when the benchmark feed is unavailable or the endpoint fails', async () => {
    mocks.getAccountPerformance.mockResolvedValueOnce({
      ...samplePerf,
      benchmark_comparison: {
        ...samplePerf.benchmark_comparison,
        status: 'unavailable',
        benchmark_unavailable: true,
        information_ratio: null,
        beta: null,
      },
    })

    const { rerender } = render(
      <PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />
    )
    expect(await screen.findByText(/Benchmark feed \(\^GSPC\) is currently unavailable/)).toBeInTheDocument()
    // Portfolio metrics & P&L bridge remain visible despite benchmark outage.
    expect(screen.getByText('+42,500.00')).toBeInTheDocument()

    mocks.getAccountPerformance.mockRejectedValueOnce(new Error('Ledger busy'))
    rerender(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="2" />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Ledger busy')
  })

  it('shows a loading placeholder until the first analytics response arrives', async () => {
    mocks.getAccountPerformance.mockReturnValueOnce(new Promise(() => {}))
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)

    expect(await screen.findByText('Loading performance analytics…')).toBeInTheDocument()
  })

  it('discloses when a ledger table reached the analytics row cap', async () => {
    mocks.getAccountPerformance.mockResolvedValueOnce({
      ...samplePerf,
      ledger_history: { rows_limit: 5000, complete: false, truncated_tables: ['fills', 'orders'] },
    })
    render(<PaperPerformanceCard accountId="desk-us-1" currency="USD" refreshKey="1" />)

    expect(
      await screen.findByText(
        /capped at the 5,000 newest rows per table; fills, orders reached the cap/
      )
    ).toBeInTheDocument()
  })
})
