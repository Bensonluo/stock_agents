// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  QUANT_API,
  type FactorEvalResponse,
  type QuantBacktestResponse,
  type QuantCatalog,
  type QuantMembershipMeta,
  type SectorNeutralizationSummary,
} from '@/lib/quant-api'
import { FactorLabPanel } from './FactorLabPanel'
import { MultiStrategyPanel } from './MultiStrategyPanel'
import { SectorNeutralizationNote } from './SectorNeutralizationNote'

const CATALOG: QuantCatalog = {
  factors: [
    {
      name: 'momentum_6_1',
      family: 'momentum',
      min_bars: 126,
      description: '6-1 month momentum.',
      requires_fundamentals: false,
    },
  ],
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
  ],
  allocation_methods: ['equal', 'inv_vol', 'risk_parity', 'hrp'],
  universes: {
    us_core_leaders: {
      id: 'us_core_leaders',
      name: 'US Core Leaders',
      market: 'us',
      description: '12 US stocks.',
      benchmark: '^GSPC',
      symbols: ['AAPL', 'MSFT', 'NVDA', 'JPM', 'BAC', 'JNJ', 'UNH', 'CAT', 'GOOGL', 'NEE', 'PG', 'XOM'],
      sectors: {
        AAPL: 'Technology',
        MSFT: 'Technology',
        NVDA: 'Technology',
        JPM: 'Financials',
        BAC: 'Financials',
        JNJ: 'Healthcare',
        UNH: 'Healthcare',
        CAT: 'Industrials',
        GOOGL: 'Communication Services',
        NEE: 'Utilities',
        PG: 'Consumer Staples',
        XOM: 'Energy',
      },
    },
  },
}

const PARTIAL_SUMMARY: SectorNeutralizationSummary = {
  min_group_size: 2,
  symbol_count: 12,
  group_sizes: { Financials: 2, Healthcare: 2, Technology: 3, __pooled__: 5 },
  pooled_symbol_count: 5,
  pooled_share: 0.4167,
  pooled_symbols: ['CAT', 'GOOGL', 'NEE', 'PG', 'XOM'],
}

const ALL_POOLED_SUMMARY: SectorNeutralizationSummary = {
  min_group_size: 2,
  symbol_count: 10,
  group_sizes: { __pooled__: 10 },
  pooled_symbol_count: 10,
  pooled_share: 1.0,
  pooled_symbols: ['GLD', 'TLT', 'XLE', 'XLF', 'XLI', 'XLK', 'XLP', 'XLU', 'XLV', 'XLY'],
}

const FACTOR_RESPONSE: FactorEvalResponse = {
  data_meta: {
    universe: 'us_core_leaders',
    market: 'us',
    period: '2y',
    bars: 250,
    loaded_symbols: CATALOG.universes.us_core_leaders.symbols,
    failed_symbols: [],
  },
  tearsheets: {
    momentum_6_1: {
      factor_name: 'momentum_6_1',
      execution: 'next_open',
      rebalance_freq: null,
      evaluated_dates: 120,
      mean_coverage: 1.0,
      turnover: { rank_autocorr_1d: 0.96, rank_autocorr_5d: 0.9, top_quantile_turnover_1d: 0.08 },
      horizons: {
        '5': {
          ic: { runs: 120, ic_mean: 0.031, ic_std: 0.14, ic_positive_rate: 0.57, icir: 0.22, t_stat: 2.1, t_stat_nw: 1.8 },
          quantiles: { n_quantiles: 4, periods: 120, mean_returns: {}, long_short_mean: 0.002, long_short_t_stat: 1.5, monotonicity: 0.8 },
        },
      },
    },
  },
  correlation_matrix: { momentum_6_1: { momentum_6_1: 1.0 } },
  sector_neutralization: PARTIAL_SUMMARY,
}

const BACKTEST_RESPONSE: QuantBacktestResponse = {
  data_meta: FACTOR_RESPONSE.data_meta,
  equity_curve: [
    { date: '2024-01-02', equity: 1_000_000, cash: 0, return: 0, drawdown: 0, turnover: 0 },
    { date: '2025-01-02', equity: 1_090_000, cash: 0, return: 0.01, drawdown: 0, turnover: 0.1 },
  ],
  metrics: { total_return: 0.09, cagr: 0.09, sharpe: 1.1, sortino: 1.4, max_drawdown: -0.06 },
  cost_attribution: {
    total_trades_sides: 4,
    total_traded_notional: 400_000,
    total_commission_and_tax: 200,
    total_slippage_cost: 80,
    total_impact_cost: 40,
    total_friction: 320,
    friction_bps_of_initial_equity: 3.2,
    avg_friction_bps_per_side: 8,
  },
  sleeve_attribution: null,
  sleeve_weights_history: [],
  latest_weights: { AAPL: 0.25 },
  trades: [],
  trades_total: 0,
  blocked_orders: [],
  blocked_orders_total: 0,
  manifest: {},
  sector_neutralization: PARTIAL_SUMMARY,
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('SectorNeutralizationNote', () => {
  it('stays hidden when no symbols are pooled or summary is absent', () => {
    const { container, rerender } = render(<SectorNeutralizationNote summary={null} />)
    expect(container.firstChild).toBeNull()

    rerender(
      <SectorNeutralizationNote
        summary={{
          min_group_size: 2,
          symbol_count: 6,
          group_sizes: { Financials: 3, Technology: 3 },
          pooled_symbol_count: 0,
          pooled_share: 0,
          pooled_symbols: [],
        }}
      />
    )
    expect(container.firstChild).toBeNull()
  })

  it('discloses partially pooled sectors and truncates long symbol lists honestly', () => {
    render(
      <SectorNeutralizationNote
        summary={{
          min_group_size: 2,
          symbol_count: 30,
          group_sizes: { Technology: 5, __pooled__: 25 },
          pooled_symbol_count: 25,
          pooled_share: 0.8333,
          pooled_symbols: ['S01', 'S02', 'S03'],
        }}
      />
    )
    const banner = screen.getByRole('status')
    expect(banner.textContent).toContain('25/30 symbols pooled')
    expect(banner.textContent).toContain('share one reference group')
    expect(banner.textContent).toContain('S01, S02, S03 (+22 more)')
  })

  it('states market-neutral-only when every active symbol is pooled', () => {
    render(<SectorNeutralizationNote summary={ALL_POOLED_SUMMARY} />)
    const banner = screen.getByRole('status')
    expect(banner.textContent).toContain('10/10 symbols pooled')
    expect(banner.textContent).toContain('market-neutral only')
  })
})

describe('Panel disclosure wiring', () => {
  it('renders the pooling note in FactorLabPanel when returned', async () => {
    vi.spyOn(QUANT_API, 'evaluateFactors').mockResolvedValue(FACTOR_RESPONSE)
    render(<FactorLabPanel catalog={CATALOG} />)

    fireEvent.click(screen.getByRole('button', { name: /evaluate factors/i }))

    await waitFor(() => {
      expect(screen.getByRole('status').textContent).toContain('5/12 symbols pooled')
    })
    expect(screen.getByRole('status').textContent).toContain('CAT, GOOGL, NEE, PG, XOM')
  })

  it('omits the pooling note in FactorLabPanel when sector_neutralization is null', async () => {
    vi.spyOn(QUANT_API, 'evaluateFactors').mockResolvedValue({
      ...FACTOR_RESPONSE,
      sector_neutralization: null,
    })
    render(<FactorLabPanel catalog={CATALOG} />)

    fireEvent.click(screen.getByRole('button', { name: /evaluate factors/i }))

    await waitFor(() => {
      expect(screen.getByText(/Factor Tearsheets/i)).toBeTruthy()
    })
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('renders the pooling note in MultiStrategyPanel when returned', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue(BACKTEST_RESPONSE)
    render(<MultiStrategyPanel catalog={CATALOG} />)

    fireEvent.click(screen.getByRole('button', { name: /run portfolio backtest/i }))

    await waitFor(() => {
      expect(screen.getByRole('status').textContent).toContain('5/12 symbols pooled')
    })
  })
})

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
  caveat: 'Latest published index membership, not point-in-time.',
}

describe('Index universe membership disclosure', () => {
  it('FactorLabPanel states the membership next to the pooling note', async () => {
    vi.spyOn(QUANT_API, 'evaluateFactors').mockResolvedValue({
      ...FACTOR_RESPONSE,
      data_meta: { ...FACTOR_RESPONSE.data_meta, universe: 'cn_csi300_index', membership: MEMBERSHIP },
    })
    render(<FactorLabPanel catalog={CATALOG} />)

    fireEvent.click(screen.getByRole('button', { name: /evaluate factors/i }))

    const note = await screen.findByRole('note', { name: /index membership/i })
    expect(note.textContent).toContain('300 members')
    expect(note.textContent).toContain('not point-in-time')
    // Each disclosure keeps its own role, so neither hides the other.
    expect(screen.getAllByRole('status')).toHaveLength(1)
    expect(screen.getByRole('status').textContent).toContain('5/12 symbols pooled')
  })

  it('MultiStrategyPanel states the membership next to the pooling note', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue({
      ...BACKTEST_RESPONSE,
      data_meta: { ...BACKTEST_RESPONSE.data_meta, universe: 'cn_csi300_index', membership: MEMBERSHIP },
    })
    render(<MultiStrategyPanel catalog={CATALOG} />)

    fireEvent.click(screen.getByRole('button', { name: /run portfolio backtest/i }))

    const note = await screen.findByRole('note', { name: /index membership/i })
    expect(note.textContent).toContain('300 members')
    expect(screen.getAllByRole('status')).toHaveLength(1)
  })

  it('shows no membership note for a run on a preset', async () => {
    vi.spyOn(QUANT_API, 'evaluateFactors').mockResolvedValue(FACTOR_RESPONSE)
    render(<FactorLabPanel catalog={CATALOG} />)

    fireEvent.click(screen.getByRole('button', { name: /evaluate factors/i }))

    await screen.findByText(/Factor Tearsheets/i)
    expect(screen.queryByRole('note')).toBeNull()
  })
})
