// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  QUANT_API,
  type FactorEvalResponse,
  type QuantBacktestResponse,
  type QuantCatalog,
  type QuantDataMeta,
  type WalkForwardResponse,
} from '@/lib/quant-api'
import type { ProviderBackoffRow } from '@/lib/provider-backoff'
import { FactorLabPanel } from './FactorLabPanel'
import { MultiStrategyPanel } from './MultiStrategyPanel'
import { ProviderBackoffNote } from './ProviderBackoffNote'
import { WalkForwardPanel } from './WalkForwardPanel'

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
  ],
  allocation_methods: ['equal', 'risk_parity'],
  universes: {
    us_core_leaders: {
      id: 'us_core_leaders',
      name: 'US Large-Cap Cross-Sector Leaders',
      market: 'us',
      description: '12 US stocks.',
      benchmark: '^GSPC',
      symbols: ['AAPL', 'MSFT'],
      sectors: { AAPL: 'Technology', MSFT: 'Technology' },
    },
  },
}

function row(overrides: Partial<ProviderBackoffRow> = {}): ProviderBackoffRow {
  return {
    state: 'paused',
    paused_until: '2026-10-22T04:04:00+00:00',
    cooldown_seconds: 300,
    consecutive_failures: 3,
    escalations: 0,
    skipped: 147,
    ...overrides,
  }
}

const OPEN = { state: 'closed', paused_until: null, consecutive_failures: 0 } as const
const PROBING = { state: 'probing', paused_until: null } as const

// What a load's data_meta carries once the back-off skipped attempts of two legs.
const BACKOFF = {
  'akshare-cn-hist': row(OPEN),
  'yfinance-hist': row(),
}

const DATA_META = { market: 'cn', bars: 240, loaded_symbols: ['600519'], failed_symbols: [], provider_backoff: BACKOFF }

const FACTOR_RESPONSE: FactorEvalResponse = { data_meta: DATA_META, tearsheets: {}, correlation_matrix: {} }

const WALK_FORWARD_RESPONSE: WalkForwardResponse = {
  data_meta: DATA_META,
  folds: [],
  oos_equity: [],
  oos_metrics: {},
  configs_tested: 0,
  trial_sharpes: [],
  deflated_sharpe: null,
  is_vs_oos_degradation: null,
}

const BACKTEST_RESPONSE: QuantBacktestResponse = {
  data_meta: DATA_META,
  equity_curve: [],
  metrics: {},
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
  sleeve_attribution: null,
  sleeve_weights_history: [],
  latest_weights: {},
  trades: [],
  trades_total: 0,
  blocked_orders: [],
  blocked_orders_total: 0,
  manifest: {},
}

const note = () => screen.getByRole('note', { name: '数据源退避' })
const rows = () => within(note()).getAllByRole('listitem').map((item) => item.textContent ?? '')

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('ProviderBackoffNote', () => {
  it('stays hidden without a report', () => {
    const { container, rerender } = render(<ProviderBackoffNote backoff={null} />)
    expect(container.firstChild).toBeNull()

    for (const absent of [undefined, {}, 'yfinance-hist', { 'yfinance-hist': { state: 'paused' } }]) {
      rerender(<ProviderBackoffNote backoff={absent} />)
      expect(container.firstChild).toBeNull()
    }
  })

  it('totals what the load skipped and what the back-off still held', () => {
    render(<ProviderBackoffNote backoff={BACKOFF} />)

    expect(note().textContent).toContain(
      '数据源退避 · 本次加载跳过 294 次 · 1 条仍暂停'
    )
  })

  it('gives each leg its own count and its state when the load ended, held legs first', () => {
    render(<ProviderBackoffNote backoff={BACKOFF} />)

    expect(rows()).toEqual([
      'yfinance-hist: 跳过 147 次 · 结束时仍暂停',
      'akshare-cn-hist: 跳过 147 次 · 结束时已恢复',
    ])
  })

  it('says where a skipped attempt left its symbol', () => {
    render(<ProviderBackoffNote backoff={BACKOFF} />)

    expect(note().textContent).toContain(
      '被跳过的请求没有发出:这些股票的历史行情改由后面的数据源提供,没有数据源提供行情的股票计入未加载。'
    )
  })

  it('names a probe that was in flight', () => {
    render(<ProviderBackoffNote backoff={{ 'akshare-cn-hist': row(PROBING) }} />)

    expect(rows()).toEqual([
      'akshare-cn-hist: 跳过 147 次 · 结束时正在试探一次',
    ])
  })

  it('uses the singular for one attempt and one leg', () => {
    render(<ProviderBackoffNote backoff={{ 'yfinance-hist': row({ skipped: 1 }) }} />)

    expect(note().textContent).toContain(
      '数据源退避 · 本次加载跳过 1 次 · 1 条仍暂停'
    )
    expect(rows()).toEqual(['yfinance-hist: 跳过 1 次 · 结束时仍暂停'])
  })

  it('reports a leg held through a load that skipped nothing, without the line about skipped attempts', () => {
    // Every history came from the store or a later leg, so the held leg cost nothing here.
    render(<ProviderBackoffNote backoff={{ 'yfinance-hist': row({ skipped: 0 }) }} />)

    expect(note().textContent).toContain(
      '数据源退避 · 本次加载跳过 0 次 · 1 条仍暂停'
    )
    expect(note().textContent).not.toContain('never made')
  })

  it('leaves out a leg it cannot read, and out of the totals too', () => {
    render(<ProviderBackoffNote backoff={{ ...BACKOFF, 'tencent-cn-hist': { ...row(), skipped: '9' } }} />)

    expect(note().textContent).toContain('本次加载跳过 294 次')
    expect(rows()).toHaveLength(2)
    expect(note().textContent).not.toContain('tencent-cn-hist')
  })
})

// A run the back-off left alone carries no block: a backend that predates it, or a load
// that skipped nothing and ended with every leg open.
const UNTOUCHED: QuantDataMeta = { ...DATA_META, provider_backoff: undefined }

const RESEARCH_PANELS = [
  {
    label: 'FactorLabPanel',
    render: () => <FactorLabPanel catalog={CATALOG} />,
    run: '开始检验',
    settled: () => screen.findByText('1 symbols'),
    spy: (data_meta: QuantDataMeta = DATA_META) =>
      vi.spyOn(QUANT_API, 'evaluateFactors').mockResolvedValue({ ...FACTOR_RESPONSE, data_meta }),
  },
  {
    label: 'WalkForwardPanel',
    render: () => <WalkForwardPanel catalog={CATALOG} />,
    run: /run purged walk-forward/i,
    settled: () => screen.findByText('样本外 夏普比率'),
    spy: (data_meta: QuantDataMeta = DATA_META) =>
      vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue({ ...WALK_FORWARD_RESPONSE, data_meta }),
  },
  {
    label: 'MultiStrategyPanel',
    render: () => <MultiStrategyPanel catalog={CATALOG} />,
    run: '开始组合回测',
    settled: () => screen.findByText('索提诺比率'),
    spy: (data_meta: QuantDataMeta = DATA_META) =>
      vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue({ ...BACKTEST_RESPONSE, data_meta }),
  },
]

describe('research panels', () => {
  it.each(RESEARCH_PANELS)('$label states what the back-off did to a run', async (panel) => {
    panel.spy()
    render(panel.render())

    fireEvent.click(screen.getByRole('button', { name: panel.run }))

    expect((await screen.findByRole('note', { name: '数据源退避' })).textContent).toContain(
      '本次加载跳过 294 次'
    )
  })

  it.each(RESEARCH_PANELS)('$label shows no note for a run the back-off left alone', async (panel) => {
    panel.spy(UNTOUCHED)
    render(panel.render())

    fireEvent.click(screen.getByRole('button', { name: panel.run }))

    // A result is on the page, and it carries no note.
    await panel.settled()
    expect(screen.queryByRole('note', { name: '数据源退避' })).toBeNull()
  })
})
