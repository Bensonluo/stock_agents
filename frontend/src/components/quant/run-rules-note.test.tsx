// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  QUANT_API,
  type QuantBacktestResponse,
  type QuantCatalog,
  type WalkForwardResponse,
  type WalkForwardRules,
} from '@/lib/quant-api'
import QuantWorkbenchPage from '@/app/quant/page'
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

const rulesNote = () => screen.getByRole('note', { name: '下单规则' })

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

// The multi-strategy form keeps its trading rules in a closed section; a role query reads only what is shown.
const shownFitSwitch = () => {
  const toggle = screen.queryByRole('button', { name: /交易规则与高级选项/ })
  if (toggle && toggle.getAttribute('aria-expanded') === 'false') fireEvent.click(toggle)
  return screen.getByRole('checkbox', { name: '按资金适配目标' })
}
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

    expect(rulesNote().textContent).toContain('下单规则 · 未启用任何一项')
    expect(rulesNote().textContent).toContain('未设换手死区、最小交易金额与现金缓冲')
  })

  it('restates the rules a run was held to', () => {
    render(<RunRulesNote rules={PAPER} />)

    expect(rulesNote().textContent).toContain('下单规则 · 4 项里启用了 4 项')
    expect(rulesNote().textContent).toContain('最小交易金额 500')
    expect(rulesNote().textContent).toContain('现金缓冲 1.00%(占资金)')
    expect(rulesNote().textContent).toContain('资金适配：开启，单只股票至多占资金 25.00%')
  })
})

describe('panel wiring', () => {
  const runWalkForward = () =>
    fireEvent.click(screen.getByRole('button', { name: /开始滚动前推检验/i }))
  const runBacktest = () =>
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))

  it('WalkForwardPanel sends the rules as the form holds them', async () => {
    const run = vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue(WALK_FORWARD_RESPONSE)
    render(<WalkForwardPanel catalog={CATALOG} />)

    const deadband = screen.getByLabelText('换手死区')
    const minTrade = screen.getByLabelText('最小交易金额')
    const cashBuffer = screen.getByLabelText('现金缓冲')
    const fitSwitch = shownFitSwitch()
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

    const deadband = screen.getByLabelText('换手死区')
    expect(deadband).toHaveProperty('min', '0')
    expect(deadband).toHaveProperty('max', '0.25')
    expect(deadband).toHaveProperty('step', '0.001')
  })

  it('WalkForwardPanel refuses a rule the backend would refuse', async () => {
    const run = vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue(WALK_FORWARD_RESPONSE)
    render(<WalkForwardPanel catalog={CATALOG} />)

    const refused: Array<[string, string, RegExp]> = [
      ['换手死区', '', /换手死区需在 0 到 0\.25 之间。/],
      ['换手死区', '-0.01', /换手死区需在 0 到 0\.25 之间。/],
      ['换手死区', '0.3', /换手死区需在 0 到 0\.25 之间。/],
      ['最小交易金额', '', /最小交易金额需不小于 0。/],
      ['最小交易金额', '-1', /最小交易金额需不小于 0。/],
      ['现金缓冲', '', /现金缓冲需不小于 0 且小于 1。/],
      ['现金缓冲', '1', /现金缓冲需不小于 0 且小于 1。/],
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

    const cash = screen.getByLabelText(/^初始资金/)
    const impact = screen.getByLabelText('冲击系数')
    const cap = screen.getByLabelText('资金适配上限')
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
    fireEvent.click(shownFitSwitch())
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

  it('names the money the cash counts in by the market of the picked universe', () => {
    const catalog: QuantCatalog = {
      ...CATALOG,
      universes: {
        ...CATALOG.universes,
        us_core_leaders: {
          id: 'us_core_leaders',
          name: 'US Core Leaders',
          market: 'us',
          description: 'US leaders.',
          benchmark: '^GSPC',
          symbols: ['AAPL', 'MSFT'],
          sectors: { AAPL: 'Technology', MSFT: 'Technology' },
        },
      },
    }
    render(<WalkForwardPanel catalog={catalog} />)

    // The first preset is the default pick, an A-share pool here.
    expect(screen.getByLabelText('初始资金（人民币）')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('股票池'), { target: { value: 'us_core_leaders' } })
    expect(screen.getByLabelText('初始资金（美元）')).toBeInTheDocument()
  })

  it('WalkForwardPanel states the bounds the backend puts on the cash, the impact and the cap', () => {
    render(<WalkForwardPanel catalog={CATALOG} />)

    const cash = screen.getByLabelText(/^初始资金/)
    const impact = screen.getByLabelText('冲击系数')
    const cap = screen.getByLabelText('资金适配上限')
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
    fireEvent.click(shownFitSwitch())

    const cash = /初始资金需为正数。/
    const impact = /平方根冲击系数需在 0 到 5 之间。/
    const cap = /资金适配的单只上限需大于 0 且不超过 1。/
    // The label, the value, what the field goes back to, and the line that refuses it.
    const refused: Array<[string, string, string, RegExp]> = [
      ['初始资金', '', '1000000', cash],
      ['初始资金', '-1000', '1000000', cash],
      ['冲击系数', '', '0.25', impact],
      ['冲击系数', '5.1', '0.25', impact],
      ['资金适配上限', '', '0.25', cap],
      ['资金适配上限', '0', '0.25', cap],
      ['资金适配上限', '1.5', '0.25', cap],
    ]
    for (const [label, value, back, alert] of refused) {
      // The cash label names the money it counts in; the rest are stated as they are.
      const field = screen.getByLabelText(label === '初始资金' ? /^初始资金/ : label)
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
    enterOutsideBounds(screen.getByLabelText('资金适配上限'), '1.5')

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

    const note = await screen.findByRole('note', { name: '下单规则' })
    expect(note.textContent).toContain('下单规则 · 4 项里启用了 4 项')
    expect(note.textContent).toContain('最小交易金额 500')
  })

  it('WalkForwardPanel says none applied for a run that states none', async () => {
    vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue({
      ...WALK_FORWARD_RESPONSE,
      rules: NONE,
    })
    render(<WalkForwardPanel catalog={CATALOG} />)

    runWalkForward()

    expect(await screen.findByRole('note', { name: '下单规则' })).toHaveTextContent(
      '下单规则 · 未启用任何一项'
    )
  })

  it('WalkForwardPanel leaves the rules note out for a response that states none', async () => {
    vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue(WALK_FORWARD_RESPONSE)
    render(<WalkForwardPanel catalog={CATALOG} />)

    runWalkForward()
    await screen.findByText('样本外 收益')

    // "None applied" would be a claim about a run whose rules the response does not state.
    expect(screen.queryByRole('note', { name: '下单规则' })).toBeNull()
  })

  it('MultiStrategyPanel restates the rules from the manifest of the run', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue({
      ...BACKTEST_RESPONSE,
      manifest: { config: { ...PAPER, initial_cash: 1_000_000, lot_size: 100 } },
    })
    render(<MultiStrategyPanel catalog={CATALOG} />)

    runBacktest()

    const note = await screen.findByRole('note', { name: '下单规则' })
    expect(note.textContent).toContain('下单规则 · 4 项里启用了 4 项')
    expect(note.textContent).toContain('换手死区 1.00%')
  })

  it('MultiStrategyPanel says none applied for a run held to no rule', async () => {
    vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue(BACKTEST_RESPONSE)
    render(<MultiStrategyPanel catalog={CATALOG} />)

    runBacktest()

    expect(await screen.findByRole('note', { name: '下单规则' })).toHaveTextContent(
      '下单规则 · 未启用任何一项'
    )
  })
})

describe('quant workbench drafts and submitted conditions', () => {
  const change = (id: string, value: string) => fireEvent.change(document.getElementById(id)!, { target: { value } })
  const tab = (name: string) => fireEvent.mouseDown(screen.getByRole('tab', { name }), { button: 0 })
  async function mount() {
    vi.spyOn(QUANT_API, 'getCatalog').mockResolvedValue({
      ...CATALOG,
      universes: {
        us: { ...CATALOG.universes.cn_csi300_index, id: 'us', market: 'us', name: 'US' },
        cn: { ...CATALOG.universes.cn_csi300_index, id: 'cn', market: 'cn', name: 'A 股行业龙头' },
      },
    })
    render(<QuantWorkbenchPage />)
    await screen.findByRole('tab', { name: '组合回测' })
    change('ms-universe', 'cn')
    change('ms-freq', 'weekly')
    change('ms-impact', '0')
    change('ms-deadband', '0')
  }

  it.each(['', '600519、000001'])('carries preset or custom inputs, preserving zero and false (%s)', async (symbols) => {
    const historical = vi.spyOn(QUANT_API, 'runBacktest').mockResolvedValue(BACKTEST_RESPONSE)
    const rolling = vi.spyOn(QUANT_API, 'runWalkForward').mockResolvedValue(WALK_FORWARD_RESPONSE)
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    await mount()
    change('ms-symbols', symbols)
    fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    await screen.findByRole('button', { name: '沿用条件做前推' })
    tab('滚动前推检验')
    expect(rolling).not.toHaveBeenCalled()
    expect(document.getElementById('wf-freq')).toHaveValue('weekly')
    expect(document.querySelector('label[for="wf-initial-cash"]')).toHaveTextContent('人民币')
    fireEvent.click(screen.getByRole('button', { name: '开始滚动前推检验' }))
    await waitFor(() => expect(rolling).toHaveBeenCalledOnce())
    for (const request of [historical.mock.calls[0][0], rolling.mock.calls[0][0]]) {
      expect(request).toMatchObject({
        rebalance_freq: 'weekly', impact_coeff: 0, turnover_deadband: 0, initial_cash: 1000000,
        fit_target_to_capital: false, ...(symbols ? { symbols: ['600519', '000001'] } : { universe: 'cn' }),
      })
      expect(request).not.toHaveProperty(symbols ? 'universe' : 'symbols')
    }
    change('wf-freq', 'daily')
    tab('组合回测')
    change('ms-freq', 'monthly')
    expect((await screen.findAllByText(/以下是上次结果/)).length).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole('button', { name: '沿用条件做前推' }))
    expect(document.getElementById('wf-freq')).toHaveValue('daily')
    fireEvent.click(screen.getByRole('button', { name: '沿用条件做前推' }))
    expect(document.getElementById('wf-freq')).toHaveValue('weekly')
    expect(confirm).toHaveBeenCalledTimes(2)
    expect(rolling).toHaveBeenCalledOnce()
  })

  it('isolates pending runs by tab, accepts the latest response, retries after failure', async () => {
    let complete!: (value: QuantBacktestResponse) => void
    const run = vi.spyOn(QUANT_API, 'runBacktest')
      .mockReturnValueOnce(new Promise((resolve) => { complete = resolve }))
      .mockResolvedValueOnce(BACKTEST_RESPONSE)
      .mockRejectedValueOnce(new Error('服务暂不可用'))
      .mockResolvedValueOnce(BACKTEST_RESPONSE)
    await mount()
    const submit = () => fireEvent.click(screen.getByRole('button', { name: '开始组合回测' }))
    submit()
    tab('滚动前推检验')
    expect(screen.getByRole('button', { name: '开始滚动前推检验' })).toBeEnabled()
    tab('组合回测')
    change('ms-freq', 'daily')
    submit()
    await screen.findByRole('button', { name: '沿用条件做前推' })
    await act(async () => complete({ ...BACKTEST_RESPONSE, manifest: { config: { ...PAPER, initial_cash: 1000000, lot_size: 100 } } }))
    expect(screen.queryByText(/以下是上次结果/)).toBeNull()
    submit()
    await screen.findByText('服务暂不可用')
    submit()
    await waitFor(() => expect(screen.queryByText('服务暂不可用')).toBeNull())
    expect(run).toHaveBeenCalledTimes(4)
  })
})
