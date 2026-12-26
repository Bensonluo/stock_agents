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

const lotNote = () => screen.getByRole('note', { name: '整手取舍' })
const cashNote = () => screen.getByRole('note', { name: '目标全为现金的调仓' })
const minimumNote = () => screen.getByRole('note', { name: '最小交易金额' })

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
      '整手取舍 · 每手 100 股 · 299 个目标股票里 188 个不足一手'
    )
    expect(lotNote().textContent).toContain(
      '它们的目标权重占资金 15.60%(18 次有目标的调仓平均)，留在了现金里：不足一手的目标不买入。'
    )
    expect(lotNote().textContent).toContain(
      '资金大约 14,072,915 时，整手取舍只会让不到 5% 的目标权重落空(每次调仓都是如此；这次运行从 250,000 起步)。'
    )
  })

  it('leaves out the lot size and the starting capital a manifest does not carry', () => {
    render(<LotFitNote lotFit={LOT_FIT} manifest={{}} />)

    expect(lotNote().textContent).toContain('整手取舍 · 299 个目标股票里 188 个不足一手')
    expect(lotNote().textContent).toContain('(每次调仓都是如此)。')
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

    expect(cashNote().textContent).toContain('目标全为现金的调仓 · 6 / 24 次')
    expect(cashNote().textContent).toContain(
      '这几次调仓没有股票带目标权重，所以什么都没买。第一次带持仓目标的调仓在 2025-07-01 执行。'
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

    expect(cashNote().textContent).toContain('目标全为现金的调仓 · 24 / 24 次')
    expect(cashNote().textContent).toContain(
      '没有哪次调仓有股票带目标权重，所以什么都没买。'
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

    expect(minimumNote().textContent).toContain('最小交易金额 500 · 299 个目标股票里 4 个低于它')
    expect(minimumNote().textContent).toContain(
      '它们的目标权重占资金 0.62%(18 次有目标的调仓平均)，在该股票未持有时留在现金里：低于最小交易金额的仓位不开仓。'
    )
  })
})

describe('panel wiring', () => {
  const run = () => fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

  it('MultiStrategyPanel states both after a run that carries the readout', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue({ ...BACKTEST_RESPONSE, lot_fit: LOT_FIT })
    render(<MultiStrategyPanel catalog={CATALOG} />)

    run()

    expect((await screen.findByRole('note', { name: '整手取舍' })).textContent).toContain(
      '299 个目标股票里 188 个不足一手'
    )
    expect(cashNote().textContent).toContain('6 / 24 次')
    // Each disclosure keeps its own role, so none hides another.
    expect(screen.getByRole('note', { name: '行情覆盖' })).toBeInTheDocument()
    expect(screen.getAllByRole('status')).toHaveLength(1)
  })

  it('shows neither for a run whose backend wrote no readout', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue({ ...BACKTEST_RESPONSE, lot_fit: undefined })
    render(<MultiStrategyPanel catalog={CATALOG} />)

    run()

    await screen.findByText('索提诺比率')
    expect(screen.queryByRole('note', { name: '整手取舍' })).toBeNull()
    expect(screen.queryByRole('note', { name: '目标全为现金的调仓' })).toBeNull()
  })

  it('reads the starting capital from the run, not from the form', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue({ ...BACKTEST_RESPONSE, lot_fit: LOT_FIT })
    render(<MultiStrategyPanel catalog={CATALOG} />)

    // The form holds its default of 1,000,000; the run recorded that it started from 250,000.
    expect(screen.getByLabelText(/^初始资金/)).toHaveProperty('value', '1000000')

    run()
    await screen.findByRole('note', { name: '整手取舍' })

    expect(lotNote().textContent).toContain('这次运行从 250,000 起步')
    // Edited after the run, the form does not reach the note on the run already made.
    fireEvent.change(screen.getByLabelText(/^初始资金/), { target: { value: '5000000' } })
    expect(lotNote().textContent).toContain('这次运行从 250,000 起步')
  })

  it('MultiStrategyPanel states the minimum trade amount beside the other two after a run that carries it', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue({ ...BACKTEST_RESPONSE, lot_fit: UNDER_MINIMUM })
    render(<MultiStrategyPanel catalog={CATALOG} />)

    run()

    expect((await screen.findByRole('note', { name: '最小交易金额' })).textContent).toContain(
      '299 个目标股票里 4 个低于它'
    )
    // Each disclosure keeps its own role, so none hides another.
    expect(lotNote()).toBeInTheDocument()
    expect(cashNote()).toBeInTheDocument()
    expect(screen.getByRole('note', { name: '行情覆盖' })).toBeInTheDocument()
  })

  it('sends the three order rules as the form holds them', async () => {
    const runBacktest = vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue(BACKTEST_RESPONSE)
    render(<MultiStrategyPanel catalog={CATALOG} />)

    // The backend holds a backtest to a 1 % deadband unless a request names one, so the
    // form starts there and sends it in so many words. At 0 the other two leave the
    // backtest on the run it had before the form asked for them.
    expect(screen.getByLabelText('换手死区')).toHaveProperty('value', '0.01')
    expect(screen.getByLabelText('最小交易金额')).toHaveProperty('value', '0')
    expect(screen.getByLabelText('现金缓冲')).toHaveProperty('value', '0')

    run()
    await waitFor(() => expect(runBacktest).toHaveBeenCalledTimes(1))
    expect(runBacktest).toHaveBeenCalledWith(
      expect.objectContaining({ turnover_deadband: 0.01, min_trade_notional: 0, cash_buffer_pct: 0 })
    )

    fireEvent.change(screen.getByLabelText('换手死区'), { target: { value: '0.005' } })
    fireEvent.change(screen.getByLabelText('最小交易金额'), { target: { value: '500' } })
    fireEvent.change(screen.getByLabelText('现金缓冲'), { target: { value: '0.01' } })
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
      ['换手死区', /换手死区需在 0 到 0\.25 之间。/],
      ['最小交易金额', /最小交易金额需不小于 0。/],
      ['现金缓冲', /现金缓冲需不小于 0 且小于 1。/],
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
      ['换手死区', '0.3', /换手死区需在 0 到 0\.25 之间。/],
      ['最小交易金额', '-1', /最小交易金额需不小于 0。/],
      ['现金缓冲', '1', /现金缓冲需不小于 0 且小于 1。/],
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

  it('names a rule field by its name and states the decimal reading under it', () => {
    render(<MultiStrategyPanel catalog={CATALOG} />)
    const deadband = screen.getByLabelText('换手死区')
    expect(deadband.closest('div')?.textContent).toContain('0.01 即 1%。')
    expect(screen.getByLabelText('现金缓冲').closest('div')?.textContent).toContain('0.01 即 1%。')
  })

  it('reads the starting capital in groups of three as the field holds it', () => {
    render(<MultiStrategyPanel catalog={CATALOG} />)
    expect(screen.getByText('即 1,000,000')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/^初始资金/), { target: { value: '2500000' } })
    expect(screen.getByText('即 2,500,000')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/^初始资金/), { target: { value: '' } })
    expect(screen.queryByText(/^即 /)).not.toBeInTheDocument()
  })
})

describe('the result area before a first run', () => {
  const start = () => fireEvent.click(screen.getByRole('button', { name: /开始组合回测/ }))

  it('says what a run will give, and gives way to the result and to a failure', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue({ ...BACKTEST_RESPONSE, lot_fit: LOT_FIT })
    render(<MultiStrategyPanel catalog={CATALOG} />)

    expect(screen.getByTestId('run-preview').textContent).toContain('各策略的资金占比')

    start()
    await screen.findByRole('note', { name: '整手取舍' })
    expect(screen.queryByTestId('run-preview')).toBeNull()
  })

  it('gives way to a refusal too', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockRejectedValue(new Error('boom'))
    render(<MultiStrategyPanel catalog={CATALOG} />)

    expect(screen.getByTestId('run-preview')).toBeInTheDocument()
    start()
    await waitFor(() => expect(screen.queryByTestId('run-preview')).toBeNull())
  })
})
