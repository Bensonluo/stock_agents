// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  QUANT_API,
  type QuantBacktestResponse,
  type QuantCatalog,
  type WalkForwardResponse,
  type WalkForwardRules,
} from '@/lib/quant-api'
import { enterOutsideBounds } from '@/test/form'
import { MultiStrategyPanel } from './MultiStrategyPanel'
import { RunRulesNote } from './RunRulesNote'
import { WalkForwardPanel } from './WalkForwardPanel'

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

const DATA_META = { market: 'cn', bars: 480, loaded_symbols: ['600000'], failed_symbols: [] }

// The five fields as a run states them, with none of the rules on and with all of them.
const NONE: WalkForwardRules = {
  turnover_deadband: 0,
  min_trade_notional: 0,
  cash_buffer_pct: 0,
  fit_target_to_capital: false,
  fit_max_weight: 0.25,
}
const PAPER: WalkForwardRules = {
  turnover_deadband: 0.01,
  min_trade_notional: 500,
  cash_buffer_pct: 0.01,
  fit_target_to_capital: true,
  fit_max_weight: 0.25,
}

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
  manifest: { config: { ...NONE, initial_cash: 1_000_000, lot_size: 100 } },
  sector_neutralization: null,
}

const rulesNote = () => screen.getByRole('note', { name: 'Run rules' })

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('RunRulesNote', () => {
  it('stays hidden without a statement it can read', () => {
    const { container, rerender } = render(<RunRulesNote rules={undefined} />)
    expect(container.firstChild).toBeNull()

    const unreadable: unknown[] = [null, {}, { ...PAPER, min_trade_notional: '500' }]
    for (const value of unreadable) {
      rerender(<RunRulesNote rules={value} />)
      expect(container.firstChild).toBeNull()
    }
  })

  it('restates a run that was held to no rule', () => {
    render(<RunRulesNote rules={NONE} />)

    expect(rulesNote().textContent).toContain('Order Rules · none applied')
    expect(rulesNote().textContent).toContain('No turnover deadband')
  })

  it('restates the rules a run was held to', () => {
    render(<RunRulesNote rules={PAPER} />)

    expect(rulesNote().textContent).toContain('Order Rules · 4 of 4 applied')
    expect(rulesNote().textContent).toContain('Minimum trade amount 500')
    expect(rulesNote().textContent).toContain('Cash buffer 1.00% of equity')
    expect(rulesNote().textContent).toContain('Capital fit on, at most 25.00% of equity per name')
  })
})

describe('panel wiring', () => {
  const runWalkForward = () =>
    fireEvent.click(screen.getByRole('button', { name: /run purged walk-forward/i }))
  const runBacktest = () =>
    fireEvent.click(screen.getByRole('button', { name: /run portfolio backtest/i }))

  it('WalkForwardPanel sends the rules as the form holds them', async () => {
    const run = vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue(WALK_FORWARD_RESPONSE)
    render(<WalkForwardPanel catalog={CATALOG} />)

    const deadband = screen.getByLabelText('Turnover Deadband (0.01 = 1%)')
    const minTrade = screen.getByLabelText('Minimum Trade Amount')
    const cashBuffer = screen.getByLabelText('Cash Buffer (0.01 = 1%)')
    const fitSwitch = screen.getByRole('checkbox', { name: 'Fit target to capital' })
    // A walk-forward that names no deadband gets the run it had, so the form starts at 0.
    expect(deadband).toHaveProperty('value', '0')
    expect(minTrade).toHaveProperty('value', '0')
    expect(cashBuffer).toHaveProperty('value', '0')
    expect(fitSwitch).not.toBeChecked()

    runWalkForward()
    await waitFor(() => expect(run).toHaveBeenCalledTimes(1))
    expect(run).toHaveBeenLastCalledWith(
      expect.objectContaining({
        turnover_deadband: 0,
        min_trade_notional: 0,
        cash_buffer_pct: 0,
        fit_target_to_capital: false,
      })
    )

    fireEvent.change(deadband, { target: { value: '0.005' } })
    fireEvent.change(minTrade, { target: { value: '500' } })
    fireEvent.change(cashBuffer, { target: { value: '0.01' } })
    fireEvent.click(fitSwitch)
    runWalkForward()
    await waitFor(() => expect(run).toHaveBeenCalledTimes(2))
    expect(run).toHaveBeenLastCalledWith(
      expect.objectContaining({
        turnover_deadband: 0.005,
        min_trade_notional: 500,
        cash_buffer_pct: 0.01,
        fit_target_to_capital: true,
      })
    )
  })

  it('WalkForwardPanel states the bound the backend puts on the deadband', () => {
    render(<WalkForwardPanel catalog={CATALOG} />)

    const deadband = screen.getByLabelText('Turnover Deadband (0.01 = 1%)')
    expect(deadband).toHaveProperty('min', '0')
    expect(deadband).toHaveProperty('max', '0.25')
    expect(deadband).toHaveProperty('step', '0.001')
  })

  it('WalkForwardPanel refuses a rule the backend would refuse', async () => {
    const run = vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue(WALK_FORWARD_RESPONSE)
    render(<WalkForwardPanel catalog={CATALOG} />)

    const refused: Array<[string, string, RegExp]> = [
      ['Turnover Deadband (0.01 = 1%)', '', /Turnover deadband must be at least 0 and at most 0\.25\./],
      ['Turnover Deadband (0.01 = 1%)', '-0.01', /Turnover deadband must be at least 0 and at most 0\.25\./],
      ['Turnover Deadband (0.01 = 1%)', '0.3', /Turnover deadband must be at least 0 and at most 0\.25\./],
      ['Minimum Trade Amount', '', /Minimum trade amount must be 0 or more\./],
      ['Minimum Trade Amount', '-1', /Minimum trade amount must be 0 or more\./],
      ['Cash Buffer (0.01 = 1%)', '', /Cash buffer must be at least 0 and below 1\./],
      ['Cash Buffer (0.01 = 1%)', '1', /Cash buffer must be at least 0 and below 1\./],
    ]
    for (const [label, value, alert] of refused) {
      // The field's own bounds are taken off, so the form's check is what refuses it.
      const field = screen.getByLabelText(label)
      enterOutsideBounds(field, value)
      runWalkForward()
      expect((await screen.findByRole('alert')).textContent).toMatch(alert)
      // Back at its default, the field stands clear of the next case.
      fireEvent.change(field, { target: { value: '0' } })
    }
    expect(run).not.toHaveBeenCalled()
  })

  it('WalkForwardPanel sends the cash, the impact coefficient and the cap as the form holds them', async () => {
    const run = vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue(WALK_FORWARD_RESPONSE)
    render(<WalkForwardPanel catalog={CATALOG} />)

    const cash = screen.getByLabelText('Initial Capital')
    const impact = screen.getByLabelText('Market Impact Coeff (Y)')
    const cap = screen.getByLabelText('Capital Fit Cap (0.25 = 25%)')
    // The backend's own three: a run sent from the form as it opens gets the run it had.
    expect(cash).toHaveProperty('value', '1000000')
    expect(impact).toHaveProperty('value', '0.25')
    expect(cap).toHaveProperty('value', '0.25')

    runWalkForward()
    await waitFor(() => expect(run).toHaveBeenCalledTimes(1))
    expect(run).toHaveBeenLastCalledWith(
      expect.objectContaining({ initial_cash: 1_000_000, impact_coeff: 0.25 })
    )
    // With the fit off the cap is not in the run, so the form sends none.
    expect(run.mock.calls[0]?.[0]).not.toHaveProperty('fit_max_weight')

    fireEvent.change(cash, { target: { value: '20000' } })
    fireEvent.change(impact, { target: { value: '0.4' } })
    fireEvent.click(screen.getByRole('checkbox', { name: 'Fit target to capital' }))
    fireEvent.change(cap, { target: { value: '0.1' } })
    runWalkForward()
    await waitFor(() => expect(run).toHaveBeenCalledTimes(2))
    expect(run).toHaveBeenLastCalledWith(
      expect.objectContaining({
        initial_cash: 20000,
        impact_coeff: 0.4,
        fit_target_to_capital: true,
        fit_max_weight: 0.1,
      })
    )
  })

  it('WalkForwardPanel states the bounds the backend puts on the cash, the impact and the cap', () => {
    render(<WalkForwardPanel catalog={CATALOG} />)

    const cash = screen.getByLabelText('Initial Capital')
    const impact = screen.getByLabelText('Market Impact Coeff (Y)')
    const cap = screen.getByLabelText('Capital Fit Cap (0.25 = 25%)')
    expect(cash).toHaveProperty('min', '10000')
    expect(cash).toHaveProperty('step', '10000')
    expect(impact).toHaveProperty('min', '0')
    expect(impact).toHaveProperty('max', '5')
    expect(cap).toHaveProperty('min', '0')
    expect(cap).toHaveProperty('max', '1')
    expect(cap).toHaveProperty('step', '0.001')
  })

  it('WalkForwardPanel refuses a number the backend would refuse', async () => {
    const run = vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue(WALK_FORWARD_RESPONSE)
    render(<WalkForwardPanel catalog={CATALOG} />)
    // The cap is read with the fit on.
    fireEvent.click(screen.getByRole('checkbox', { name: 'Fit target to capital' }))

    const cash = /Initial capital must be a positive number\./
    const impact = /Square-root impact coefficient must be between 0 and 5\./
    const cap = /Capital fit cap must be above 0 and at most 1\./
    // The label, the value, what the field goes back to, and the line that refuses it.
    const refused: Array<[string, string, string, RegExp]> = [
      ['Initial Capital', '', '1000000', cash],
      ['Initial Capital', '-1000', '1000000', cash],
      ['Market Impact Coeff (Y)', '', '0.25', impact],
      ['Market Impact Coeff (Y)', '5.1', '0.25', impact],
      ['Capital Fit Cap (0.25 = 25%)', '', '0.25', cap],
      ['Capital Fit Cap (0.25 = 25%)', '0', '0.25', cap],
      ['Capital Fit Cap (0.25 = 25%)', '1.5', '0.25', cap],
    ]
    for (const [label, value, back, alert] of refused) {
      const field = screen.getByLabelText(label)
      // The field's own bounds are taken off, so the form's check is what refuses it.
      enterOutsideBounds(field, value)
      runWalkForward()
      expect((await screen.findByRole('alert')).textContent).toMatch(alert)
      // Back at its default, the field stands clear of the next case.
      fireEvent.change(field, { target: { value: back } })
    }
    expect(run).not.toHaveBeenCalled()
  })

  it('WalkForwardPanel sends no cap with the fit off, whatever the cap field holds', async () => {
    const run = vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue(WALK_FORWARD_RESPONSE)
    render(<WalkForwardPanel catalog={CATALOG} />)
    // With the fit off the cap is not in the run, so a cap the backend would refuse is
    // not a reason to hold the run back.
    enterOutsideBounds(screen.getByLabelText('Capital Fit Cap (0.25 = 25%)'), '1.5')

    runWalkForward()
    await waitFor(() => expect(run).toHaveBeenCalledTimes(1))

    expect(screen.queryByRole('alert')).toBeNull()
    expect(run.mock.calls[0]?.[0]).not.toHaveProperty('fit_max_weight')
  })

  it('WalkForwardPanel restates the rules the run was held to, not the ones the form holds', async () => {
    vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue({
      ...WALK_FORWARD_RESPONSE,
      rules: PAPER,
    })
    render(<WalkForwardPanel catalog={CATALOG} />)

    runWalkForward()

    const note = await screen.findByRole('note', { name: 'Run rules' })
    expect(note.textContent).toContain('Order Rules · 4 of 4 applied')
    expect(note.textContent).toContain('Minimum trade amount 500')
  })

  it('WalkForwardPanel says none applied for a run that states none', async () => {
    vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue({
      ...WALK_FORWARD_RESPONSE,
      rules: NONE,
    })
    render(<WalkForwardPanel catalog={CATALOG} />)

    runWalkForward()

    expect(await screen.findByRole('note', { name: 'Run rules' })).toHaveTextContent(
      'Order Rules · none applied'
    )
  })

  it('WalkForwardPanel leaves the rules note out for a response that states none', async () => {
    vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue(WALK_FORWARD_RESPONSE)
    render(<WalkForwardPanel catalog={CATALOG} />)

    runWalkForward()
    await screen.findByText('OOS Return')

    // "None applied" would be a claim about a run whose rules the response does not state.
    expect(screen.queryByRole('note', { name: 'Run rules' })).toBeNull()
  })

  it('MultiStrategyPanel restates the rules from the manifest of the run', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue({
      ...BACKTEST_RESPONSE,
      manifest: { config: { ...PAPER, initial_cash: 1_000_000, lot_size: 100 } },
    })
    render(<MultiStrategyPanel catalog={CATALOG} />)

    runBacktest()

    const note = await screen.findByRole('note', { name: 'Run rules' })
    expect(note.textContent).toContain('Order Rules · 4 of 4 applied')
    expect(note.textContent).toContain('Turnover deadband 1.00%')
  })

  it('MultiStrategyPanel says none applied for a run held to no rule', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue(BACKTEST_RESPONSE)
    render(<MultiStrategyPanel catalog={CATALOG} />)

    runBacktest()

    expect(await screen.findByRole('note', { name: 'Run rules' })).toHaveTextContent(
      'Order Rules · none applied'
    )
  })
})
