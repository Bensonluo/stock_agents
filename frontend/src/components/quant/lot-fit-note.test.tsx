// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { LotFitLast } from '@/lib/lot-fit'
import {
  QUANT_API,
  type LotFitSummary,
  type QuantBacktestResponse,
  type QuantCatalog,
  type SectorNeutralizationSummary,
} from '@/lib/quant-api'
import { enterOutsideBounds } from '@/test/form'
import { CashTargetNote } from './CashTargetNote'
import { LotFitNote } from './LotFitNote'
import { MinimumTradeNote } from './MinimumTradeNote'
import { MultiStrategyPanel } from './MultiStrategyPanel'

const CATALOG: QuantCatalog = {
  factors: [],
  strategies: [
    {
      id: 'defensive',
      name: 'Defensive Risk Parity / HRP',
      family: 'defensive',
      description: 'Defensive sizing.',
      requires_fundamentals: false,
    },
  ],
  allocation_methods: ['risk_parity'],
  universes: {
    cn_csi300_index: {
      id: 'cn_csi300_index',
      name: 'CSI 300 Index',
      market: 'cn',
      description: '300 A-shares.',
      benchmark: '000300',
      symbols: ['600000', '600036'],
      sectors: { '600000': 'Financials', '600036': 'Financials' },
    },
  },
}

// The reading at the last rebalance that had a target.
const LAST: LotFitLast = {
  date: '2026-12-01',
  target_names: 300,
  target_gross: 0.92,
  below_lot_names: 149,
  below_lot_weight: 0.102,
  capital_full_fit: 752_056_714,
  capital_fit_share: 3_404_308,
}

// The readout of the default monthly run on a 300-name index universe, as the backend
// writes it: every average covers the 18 rebalances that had a target.
const LOT_FIT: LotFitSummary = {
  rebalances: 24,
  idle_rebalances: 6,
  fit_share: 0.95,
  first_target_date: '2025-07-01',
  avg_target_names: 299.1,
  avg_below_lot_names: 188.1,
  avg_below_lot_weight: 0.156,
  capital_fit_share_max: 14_072_915,
  last: LAST,
}

// What a minimum trade amount of 500 kept out of the same run, as a backend that takes
// the rule writes it: two averages and three fields on the last reading.
const UNDER_MINIMUM: LotFitSummary = {
  ...LOT_FIT,
  avg_below_min_names: 4.6,
  avg_below_min_weight: 0.0062,
  last: { ...LAST, min_trade_notional: 500, below_min_names: 3, below_min_weight: 0.0041 },
}

// The run started from 250,000: less than the panel's form offers, so a note that reads
// the form instead of the manifest says so.
const MANIFEST = { config: { initial_cash: 250_000, lot_size: 100 } }

// A pooling summary that is shown, so the checks cover disclosures that share the page.
const POOLING: SectorNeutralizationSummary = {
  min_group_size: 2,
  symbol_count: 4,
  group_sizes: { Financials: 2, __pooled__: 2 },
  pooled_symbol_count: 2,
  pooled_share: 0.5,
  pooled_symbols: ['600000', '600036'],
}

const BACKTEST_RESPONSE: QuantBacktestResponse = {
  data_meta: { market: 'cn', bars: 480, loaded_symbols: ['600000'], failed_symbols: [] },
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
  manifest: MANIFEST,
  sector_neutralization: POOLING,
}

const lotNote = () => screen.getByRole('note', { name: /lot fit/i })
const cashNote = () => screen.getByRole('note', { name: /all-cash targets/i })
const minimumNote = () => screen.getByRole('note', { name: 'Minimum trade amount' })

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('LotFitNote', () => {
  it('stays hidden without a readout it can read', () => {
    const { container, rerender } = render(<LotFitNote lotFit={null} manifest={MANIFEST} />)
    expect(container.firstChild).toBeNull()

    for (const absent of [undefined, {}, { ...LOT_FIT, avg_below_lot_weight: '0.156' }]) {
      rerender(<LotFitNote lotFit={absent} manifest={MANIFEST} />)
      expect(container.firstChild).toBeNull()
    }
  })

  it('stays hidden while lots kept less than one target name out per rebalance', () => {
    // 100,000,000 of equity with lots of one share: what lots left in cash is a rounding error.
    const rounding = { ...LOT_FIT, avg_below_lot_names: 0.0556, avg_below_lot_weight: 0.0000016 }
    const { container } = render(<LotFitNote lotFit={rounding} manifest={MANIFEST} />)

    expect(container.firstChild).toBeNull()
  })

  it('states what the lots kept out, and the equity at which they would have kept little', () => {
    render(<LotFitNote lotFit={LOT_FIT} manifest={MANIFEST} />)

    expect(lotNote().textContent).toContain(
      'Lot Fit · lots of 100 shares · 188 of 299 target names below one lot'
    )
    expect(lotNote().textContent).toContain(
      'Their target weight, 15.60% of equity on average over the 18 rebalances that had a target, stayed in cash: a target worth less than one lot buys no shares.'
    )
    expect(lotNote().textContent).toContain(
      'With about 14,072,915 of equity, lots would have kept under 5% of the target weight out at every rebalance; this run started from 250,000.'
    )
  })

  it('leaves out the lot size and the starting capital a manifest does not carry', () => {
    render(<LotFitNote lotFit={LOT_FIT} manifest={{}} />)

    expect(lotNote().textContent).toContain('Lot Fit · 188 of 299 target names below one lot')
    expect(lotNote().textContent).toContain('out at every rebalance.')
    expect(lotNote().textContent).not.toContain('started from')
  })
})

describe('CashTargetNote', () => {
  it('stays hidden when every rebalance had a target, or without a readout it can read', () => {
    const { container, rerender } = render(<CashTargetNote lotFit={{ ...LOT_FIT, idle_rebalances: 0 }} />)
    expect(container.firstChild).toBeNull()

    for (const absent of [null, undefined, {}, { ...LOT_FIT, first_target_date: 7 }]) {
      rerender(<CashTargetNote lotFit={absent} />)
      expect(container.firstChild).toBeNull()
    }
  })

  it('states how many rebalances had an all-cash target, and when the first one did not', () => {
    render(<CashTargetNote lotFit={LOT_FIT} />)

    expect(cashNote().textContent).toContain('All-cash Targets · 6 of 24 rebalances')
    expect(cashNote().textContent).toContain(
      'No name carried a target weight at those rebalances, so nothing was bought. The first rebalance with a target for positions was executed on 2025-07-01.'
    )
  })

  it('states a run whose every rebalance had an all-cash target', () => {
    const never = {
      ...LOT_FIT,
      idle_rebalances: 24,
      first_target_date: null,
      avg_target_names: 0,
      avg_below_lot_names: 0,
      avg_below_lot_weight: 0,
      capital_fit_share_max: 0,
      last: null,
    }
    render(<CashTargetNote lotFit={never} />)

    expect(cashNote().textContent).toContain('All-cash Targets · 24 of 24 rebalances')
    expect(cashNote().textContent).toContain(
      'No name carried a target weight at any rebalance, so nothing was bought.'
    )
  })
})

describe('MinimumTradeNote', () => {
  it('stays hidden without a readout it can read, and where the backend states no minimum', () => {
    const { container, rerender } = render(<MinimumTradeNote lotFit={null} />)
    expect(container.firstChild).toBeNull()

    for (const absent of [undefined, {}, LOT_FIT, { ...LOT_FIT, avg_below_lot_weight: '0.156' }]) {
      rerender(<MinimumTradeNote lotFit={absent} />)
      expect(container.firstChild).toBeNull()
    }
  })

  it('stays hidden while the minimum trade amount held less than one target name out per rebalance', () => {
    const rounding = { ...UNDER_MINIMUM, avg_below_min_names: 0.07, avg_below_min_weight: 0.00001 }
    const { container } = render(<MinimumTradeNote lotFit={rounding} />)

    expect(container.firstChild).toBeNull()
  })

  it('stays hidden where the averages state a minimum the last reading does not', () => {
    // One group without the other does not read, so there is no amount to state.
    const half = { ...LOT_FIT, avg_below_min_names: 4.6, avg_below_min_weight: 0.0062 }
    const { container } = render(<MinimumTradeNote lotFit={half} />)

    expect(container.firstChild).toBeNull()
  })

  it('states the minimum trade amount, the names it kept out and the weight that left in cash', () => {
    render(<MinimumTradeNote lotFit={UNDER_MINIMUM} />)

    expect(minimumNote().textContent).toContain('Minimum Trade Amount 500 · 4 of 299 target names below it')
    expect(minimumNote().textContent).toContain(
      'Their target weight, 0.62% of equity on average over the 18 rebalances that had a target, stays in cash where the name is not held: a position worth less than the minimum trade amount is not opened.'
    )
  })
})

describe('panel wiring', () => {
  const run = () => fireEvent.click(screen.getByRole('button', { name: /run portfolio backtest/i }))

  it('MultiStrategyPanel states both after a run that carries the readout', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue({ ...BACKTEST_RESPONSE, lot_fit: LOT_FIT })
    render(<MultiStrategyPanel catalog={CATALOG} />)

    run()

    expect((await screen.findByRole('note', { name: /lot fit/i })).textContent).toContain(
      '188 of 299 target names below one lot'
    )
    expect(cashNote().textContent).toContain('6 of 24 rebalances')
    // Each disclosure keeps its own role, so none hides another.
    expect(screen.getAllByRole('note')).toHaveLength(2)
    expect(screen.getAllByRole('status')).toHaveLength(1)
  })

  it('shows neither for a run whose backend wrote no readout', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue({ ...BACKTEST_RESPONSE, lot_fit: undefined })
    render(<MultiStrategyPanel catalog={CATALOG} />)

    run()

    await screen.findByText('Sortino')
    expect(screen.queryByRole('note')).toBeNull()
  })

  it('reads the starting capital from the run, not from the form', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue({ ...BACKTEST_RESPONSE, lot_fit: LOT_FIT })
    render(<MultiStrategyPanel catalog={CATALOG} />)

    // The form holds its default of 1,000,000; the run recorded that it started from 250,000.
    expect(screen.getByLabelText('Initial Capital')).toHaveProperty('value', '1000000')

    run()
    await screen.findByRole('note', { name: /lot fit/i })

    expect(lotNote().textContent).toContain('this run started from 250,000')
    // Edited after the run, the form does not reach the note on the run already made.
    fireEvent.change(screen.getByLabelText('Initial Capital'), { target: { value: '5000000' } })
    expect(lotNote().textContent).toContain('this run started from 250,000')
  })

  it('MultiStrategyPanel states the minimum trade amount beside the other two after a run that carries it', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue({ ...BACKTEST_RESPONSE, lot_fit: UNDER_MINIMUM })
    render(<MultiStrategyPanel catalog={CATALOG} />)

    run()

    expect((await screen.findByRole('note', { name: 'Minimum trade amount' })).textContent).toContain(
      '4 of 299 target names below it'
    )
    // Each disclosure keeps its own role, so none hides another.
    expect(screen.getAllByRole('note')).toHaveLength(3)
  })

  it('sends the three order rules as the form holds them', async () => {
    const runBacktest = vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue(BACKTEST_RESPONSE)
    render(<MultiStrategyPanel catalog={CATALOG} />)

    // The backend holds a backtest to a 1 % deadband unless a request names one, so the
    // form starts there and sends it in so many words. At 0 the other two leave the
    // backtest on the run it had before the form asked for them.
    expect(screen.getByLabelText('Turnover Deadband (0.01 = 1%)')).toHaveProperty('value', '0.01')
    expect(screen.getByLabelText('Minimum Trade Amount')).toHaveProperty('value', '0')
    expect(screen.getByLabelText('Cash Buffer (0.01 = 1%)')).toHaveProperty('value', '0')

    run()
    await waitFor(() => expect(runBacktest).toHaveBeenCalledTimes(1))
    expect(runBacktest).toHaveBeenCalledWith(
      expect.objectContaining({ turnover_deadband: 0.01, min_trade_notional: 0, cash_buffer_pct: 0 })
    )

    fireEvent.change(screen.getByLabelText('Turnover Deadband (0.01 = 1%)'), { target: { value: '0.005' } })
    fireEvent.change(screen.getByLabelText('Minimum Trade Amount'), { target: { value: '500' } })
    fireEvent.change(screen.getByLabelText('Cash Buffer (0.01 = 1%)'), { target: { value: '0.01' } })
    run()
    await waitFor(() => expect(runBacktest).toHaveBeenCalledTimes(2))
    // The rules a paper account trades under.
    expect(runBacktest).toHaveBeenLastCalledWith(
      expect.objectContaining({ turnover_deadband: 0.005, min_trade_notional: 500, cash_buffer_pct: 0.01 })
    )
  })

  it('sends nothing while a rule is left blank, and says what the field takes', async () => {
    const runBacktest = vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue(BACKTEST_RESPONSE)
    render(<MultiStrategyPanel catalog={CATALOG} />)

    const blank: Array<[string, RegExp]> = [
      ['Turnover Deadband (0.01 = 1%)', /Turnover deadband must be at least 0 and at most 0\.25\./],
      ['Minimum Trade Amount', /Minimum trade amount must be 0 or more\./],
      ['Cash Buffer (0.01 = 1%)', /Cash buffer must be at least 0 and below 1\./],
    ]
    for (const [label, alert] of blank) {
      fireEvent.change(screen.getByLabelText(label), { target: { value: '' } })
      run()
      expect((await screen.findByRole('alert')).textContent).toMatch(alert)
      // Back at 0, which every field takes, the field stands clear of the next one.
      fireEvent.change(screen.getByLabelText(label), { target: { value: '0' } })
    }
    expect(runBacktest).not.toHaveBeenCalled()
  })

  it('sends nothing while a rule is outside what the backend takes', async () => {
    const runBacktest = vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue(BACKTEST_RESPONSE)
    render(<MultiStrategyPanel catalog={CATALOG} />)

    const outside: Array<[string, string, RegExp]> = [
      ['Turnover Deadband (0.01 = 1%)', '0.3', /Turnover deadband must be at least 0 and at most 0\.25\./],
      ['Minimum Trade Amount', '-1', /Minimum trade amount must be 0 or more\./],
      ['Cash Buffer (0.01 = 1%)', '1', /Cash buffer must be at least 0 and below 1\./],
    ]
    for (const [label, value, alert] of outside) {
      // The field's own bounds are taken off, so the form's check is what refuses it.
      const field = screen.getByLabelText(label)
      enterOutsideBounds(field, value)
      run()
      expect((await screen.findByRole('alert')).textContent).toMatch(alert)
      // Back at 0, which every field takes, the field stands clear of the next one.
      fireEvent.change(field, { target: { value: '0' } })
    }
    expect(runBacktest).not.toHaveBeenCalled()
  })
})
