// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { LotFitSummary } from '@/lib/lot-fit'
import {
  QUANT_API,
  type CapitalFitReadout,
  type CapitalFitSummary,
  type QuantBacktestResponse,
  type QuantCatalog,
} from '@/lib/quant-api'
import { CapitalFitNote } from './CapitalFitNote'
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

// The readout of a run with the fit on over a 300-name index universe, as the backend
// writes it: every average covers the 18 rebalances that had a target.
const CAPITAL_FIT: CapitalFitSummary = {
  rebalances: 24,
  idle_rebalances: 6,
  max_weight: 0.25,
  first_target_date: '2025-07-01',
  avg_target_names: 299.1111,
  avg_kept_names: 99.0,
  avg_kept_share: 0.743227,
  avg_scale: 1.352029,
  avg_gross: 0.575874,
  capped_names_total: 0,
  last: {
    date: '2026-12-01',
    target_names: 300,
    kept_names: 111,
    target_gross: 0.861865,
    kept_weight: 0.724288,
    gross: 0.861865,
    scale: 1.189948,
    capped_names: 0,
    max_weight: 0.25,
  },
}

// What the fit read on the wire: the same readout under a switch that says it ran.
const ON_THE_WIRE: CapitalFitReadout = { applied: true, ...CAPITAL_FIT }

// The lot-fit readout of the same run without the fit: lots kept names out of the book.
const LOT_FIT: LotFitSummary = {
  rebalances: 24,
  idle_rebalances: 6,
  fit_share: 0.95,
  first_target_date: '2025-07-01',
  avg_target_names: 299.1,
  avg_below_lot_names: 188.1,
  avg_below_lot_weight: 0.156,
  capital_fit_share_max: 14_072_915,
  last: {
    date: '2026-12-01',
    target_names: 300,
    target_gross: 0.92,
    below_lot_names: 149,
    below_lot_weight: 0.102,
    capital_full_fit: 752_056_714,
    capital_fit_share: 3_404_308,
  },
}

const MANIFEST = { config: { initial_cash: 250_000, lot_size: 100 } }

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
  sector_neutralization: null,
}

const fitNote = () => screen.getByRole('note', { name: 'Capital fit' })

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('CapitalFitNote', () => {
  it('stays hidden without a readout it can read', () => {
    const { container, rerender } = render(<CapitalFitNote capitalFit={null} manifest={MANIFEST} />)
    expect(container.firstChild).toBeNull()

    const absent: unknown[] = [undefined, {}, { applied: true }, { ...ON_THE_WIRE, avg_scale: '1.352029' }]
    for (const value of absent) {
      rerender(<CapitalFitNote capitalFit={value} manifest={MANIFEST} />)
      expect(container.firstChild).toBeNull()
    }
  })

  it('stays hidden for a run that did not use the fit', () => {
    // The backend writes the switch and nothing else.
    const { container } = render(<CapitalFitNote capitalFit={{ applied: false }} manifest={MANIFEST} />)

    expect(container.firstChild).toBeNull()
  })

  it('stays hidden for a run whose every rebalance had a target of cash alone', () => {
    // Nothing was fitted, so there is nothing to state about the fit.
    const never = {
      ...ON_THE_WIRE,
      idle_rebalances: 24,
      first_target_date: null,
      avg_target_names: 0,
      avg_kept_names: 0,
      avg_kept_share: 0,
      avg_scale: 0,
      avg_gross: 0,
      capped_names_total: 0,
      last: null,
    }
    const { container } = render(<CapitalFitNote capitalFit={never} manifest={MANIFEST} />)

    expect(container.firstChild).toBeNull()
  })

  it('states how many names were kept, what they carried, and the cap on a kept name', () => {
    render(<CapitalFitNote capitalFit={ON_THE_WIRE} manifest={MANIFEST} />)

    expect(fitNote().textContent).toContain(
      'Capital Fit · lots of 100 shares · 99 of 299 target names kept on average'
    )
    expect(fitNote().textContent).toContain(
      "The kept names carried 74.32% of the target's weight on average and were scaled up by 1.35, to 57.59% of equity."
    )
    expect(fitNote().textContent).toContain('No kept name was cut to the cap of 25.00% of equity.')
  })

  it('states the cap where it cut names down to it', () => {
    const capped = { ...ON_THE_WIRE, max_weight: 0.1, capped_names_total: 6 }
    render(<CapitalFitNote capitalFit={capped} manifest={MANIFEST} />)

    expect(fitNote().textContent).toContain(
      'The cap of 10.00% of equity cut 6 kept names down to it over the run; a name counts once a rebalance.'
    )
    expect(fitNote().textContent).not.toContain('No kept name was cut')
  })

  it('leaves out the lot size a manifest does not carry', () => {
    render(<CapitalFitNote capitalFit={ON_THE_WIRE} manifest={{}} />)

    expect(fitNote().textContent).toContain('Capital Fit · 99 of 299 target names kept on average')
  })
})

// The multi-strategy form keeps its trading rules in a closed section; a role query reads only what is shown.
const shownFitSwitch = () => {
  const toggle = screen.queryByRole('button', { name: /交易规则与高级选项/ })
  if (toggle && toggle.getAttribute('aria-expanded') === 'false') fireEvent.click(toggle)
  return screen.getByRole('checkbox', { name: '按资金适配目标' })
}
describe('panel wiring', () => {
  const run = () => fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
  const fitSwitch = () => shownFitSwitch()

  it('MultiStrategyPanel states it after a run that carries the readout, beside the lot-fit note', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue({
      ...BACKTEST_RESPONSE,
      capital_fit: ON_THE_WIRE,
      lot_fit: LOT_FIT,
    })
    render(<MultiStrategyPanel catalog={CATALOG} />)

    run()

    expect((await screen.findByRole('note', { name: 'Capital fit' })).textContent).toContain(
      '99 of 299 target names kept on average'
    )
    expect(screen.getByRole('note', { name: /lot fit/i }).textContent).toContain(
      '188 of 299 target names below one lot'
    )
    // Each disclosure keeps its own role and its own name, so neither hides the other.
    expect(screen.getAllByRole('note', { name: 'Capital fit' })).toHaveLength(1)
    expect(screen.getAllByRole('note', { name: /^lot fit$/i })).toHaveLength(1)
  })

  it('shows none for a run that did not use the fit, nor for a response without the readout', async () => {
    const unreadable: unknown[] = [
      { applied: false },
      undefined,
      { ...ON_THE_WIRE, avg_scale: '1.352029' },
    ]
    for (const capitalFit of unreadable) {
      vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue({
        ...BACKTEST_RESPONSE,
        capital_fit: capitalFit as QuantBacktestResponse['capital_fit'],
      })
      const view = render(<MultiStrategyPanel catalog={CATALOG} />)
      run()
      await screen.findByText('索提诺比率')
      expect(screen.queryByRole('note', { name: 'Capital fit' })).toBeNull()
      view.unmount()
    }
  })

  it('sends the switch as the form holds it', async () => {
    const runBacktest = vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue(BACKTEST_RESPONSE)
    render(<MultiStrategyPanel catalog={CATALOG} />)

    // Off, a backtest runs on the target it was given, as every run did before the rule.
    expect(fitSwitch()).not.toBeChecked()
    run()
    await waitFor(() => expect(runBacktest).toHaveBeenCalledTimes(1))
    expect(runBacktest).toHaveBeenLastCalledWith(expect.objectContaining({ fit_target_to_capital: false }))

    fireEvent.click(fitSwitch())
    run()
    await waitFor(() => expect(runBacktest).toHaveBeenCalledTimes(2))
    expect(runBacktest).toHaveBeenLastCalledWith(expect.objectContaining({ fit_target_to_capital: true }))
  })
})
