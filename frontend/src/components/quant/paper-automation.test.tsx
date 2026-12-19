// @vitest-environment jsdom
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useCallback, useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type {
  LiveMarkResponse,
  OMSAccount,
  OMSAccountDetail,
  PaperCycleAccountReport,
  PaperCycleResult,
  PaperCycleRunRecord,
  PaperCycleStatus,
  PaperMandate,
  PaperMandateRequest,
  QuantCatalog,
} from '@/lib/quant-api'

const mocks = vi.hoisted(() => ({
  setMandate: vi.fn(),
  deleteMandate: vi.fn(),
  markToMarketLive: vi.fn(),
  runDailyCycle: vi.fn(),
  getCycleStatus: vi.fn(),
  getCycleHistory: vi.fn(),
}))

vi.mock('@/lib/quant-api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/quant-api')>()
  return {
    ...actual,
    QUANT_API: { ...actual.QUANT_API, ...mocks },
  }
})

import { PaperAutomationCard, STATUS_POLL_MS } from './PaperAutomationCard'

const catalog: QuantCatalog = {
  factors: [],
  strategies: [
    { id: 'cross_sectional', name: 'Cross-Sectional Multi-Factor', family: 'cross_sectional', description: '' },
    { id: 'dual_momentum', name: 'Dual Momentum', family: 'time_series', description: '' },
    { id: 'defensive', name: 'Defensive Risk Parity / HRP', family: 'defensive', description: '' },
  ],
  // "static" needs fixed sleeve weights no live-signal request can carry.
  allocation_methods: ['equal', 'inv_vol', 'risk_parity', 'hrp', 'static'],
  universes: {
    us_core_leaders: {
      id: 'us_core_leaders',
      name: 'US Large-Cap Cross-Sector Leaders',
      market: 'us',
      description: '',
      benchmark: '^GSPC',
      symbols: ['AAPL', 'MSFT', 'NVDA'],
      sectors: {},
    },
    cn_leaders: {
      id: 'cn_leaders',
      name: 'CN Large-Cap Leaders',
      market: 'cn',
      description: '',
      benchmark: '000300',
      symbols: ['600519'],
      sectors: {},
    },
  },
  index_universes: {
    cn_csi300_index: {
      id: 'cn_csi300_index',
      name: 'China A-Share CSI 300 Index Members',
      market: 'cn',
      description: 'The published members of the CSI 300.',
      benchmark: '000001.SS',
      index_code: '000300',
      point_in_time: false,
      caveat: 'Latest published index membership, not point-in-time.',
    },
  },
}

const account: OMSAccount = {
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
    { symbol: 'AAPL', shares: 500, avg_cost: 200, bought_today: 0, last_price: 210, market_value: 105000, unrealized_pnl: 5000 },
    { symbol: 'MSFT', shares: 100, avg_cost: 500, bought_today: 0, last_price: 505, market_value: 50500, unrealized_pnl: 500 },
  ],
}

const savedMandate: PaperMandate = {
  enabled: true,
  universe: 'us_core_leaders',
  symbols: [],
  period: '2y',
  strategies: ['cross_sectional', 'dual_momentum', 'defensive'],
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

function detailWith(mandate: PaperMandate | null): OMSAccountDetail {
  return { account, mandate, orders: [], fills: [], nav_history: [] }
}

const idleStatus: PaperCycleStatus = {
  scheduler: { enabled: true, time: '16:00', next_run_at: '2026-12-04T16:00:00' },
  last_run_at: null,
  last_result: null,
  running: false,
}

function report(overrides: Partial<PaperCycleAccountReport>): PaperCycleAccountReport {
  return {
    account_id: 'desk-us-1',
    status: 'marked',
    as_of: '2026-12-03',
    reason: null,
    error: null,
    nav: null,
    rebalance_due: false,
    rebalance_id: null,
    rebalance_trigger: null,
    fills: 0,
    rejected: 0,
    rejected_orders: [],
    blocked_symbols: [],
    drawdown: 0,
    drawdown_breach: false,
    missing_symbols: [],
    stale_symbols: [],
    signal_meta: {},
    ...overrides,
  }
}

const cycleRun: PaperCycleResult = {
  ran_at: '2026-12-03T16:00:00.123456',
  as_of: '2026-12-03',
  accounts: [
    report({
      status: 'rebalanced',
      rebalance_due: true,
      rebalance_id: 'auto-2026-12-03',
      fills: 6,
      rejected: 1,
      rejected_orders: [
        { symbol: 'NVDA', side: 'buy', shares: 100, violations: ['max_single_weight:NVDA=0.2700>0.2500'] },
      ],
      stale_symbols: ['TSLA'],
      drawdown: 0.112,
      signal_meta: { drawdown_scale: 0.88 },
      nav: {
        account_id: 'desk-us-1',
        as_of: '2026-12-03',
        equity: 256000,
        cash: 40000,
        market_value: 216000,
        drawdown: 0.0116,
        daily_return: 0.004,
        positions_count: 3,
        turnover: 0.12,
      },
    }),
    report({ account_id: 'desk-cn-1', status: 'failed', reason: 'no_fresh_marks' }),
    report({ account_id: 'desk-paused', status: 'skipped', reason: 'mandate_disabled', as_of: null }),
  ],
  summary: { total: 3, marked: 0, rebalanced: 1, skipped: 1, failed: 1 },
}

const liveMark: LiveMarkResponse = {
  account_id: 'desk-us-1',
  as_of: '2026-12-02',
  equity: 256000,
  cash: 50000,
  market_value: 206000,
  drawdown: 0.0116,
  daily_return: 0.004,
  positions_count: 2,
  turnover: 0,
  prices: { AAPL: 212, MSFT: 505 },
  mark_dates: { AAPL: '2026-12-02', MSFT: '2026-12-01' },
  stale_symbols: ['MSFT'],
}

// Mirrors PaperOMSPanel: one error surface for every write, and the account detail is
// only ever replaced through the callbacks the card is handed.
function renderCard(initial: OMSAccountDetail = detailWith(null), initialBusy = false) {
  const onChanged = vi.fn().mockResolvedValue(undefined)
  function Harness() {
    const [detail, setDetail] = useState(initial)
    const [error, setError] = useState<string | null>(null)
    const onBusy = useCallback(async (task: () => Promise<void>, fallback: string) => {
      try {
        await task()
      } catch (err) {
        setError(err instanceof Error ? err.message : fallback)
      }
    }, [])
    return (
      <>
        {error && <div role="alert">{error}</div>}
        <PaperAutomationCard
          catalog={catalog}
          detail={detail}
          busy={initialBusy}
          onBusy={onBusy}
          onChanged={onChanged}
          onMandateSaved={(mandate) => setDetail((prev) => ({ ...prev, mandate }))}
        />
      </>
    )
  }
  render(<Harness />)
  return { onChanged }
}

// The server stores what it was asked to store, with the preset/symbol-list split normalized.
function echoMandate() {
  mocks.setMandate.mockImplementation(async (_id: string, payload: PaperMandateRequest) => ({
    account_id: 'desk-us-1',
    mandate: { ...payload, symbols: payload.symbols ?? [] },
  }))
}

function stubVisibility(value: DocumentVisibilityState): () => void {
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => value })
  return () => {
    delete (document as { visibilityState?: unknown }).visibilityState
  }
}

async function ready() {
  await screen.findByText('每个交易日 16:00 定时运行 · 下次运行 2026-12-04T16:00:00')
}

function optionValues(select: HTMLElement): string[] {
  return within(select)
    .getAllByRole('option')
    .map((option) => (option as HTMLOptionElement).value)
}

describe('PaperAutomationCard', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.getCycleStatus.mockResolvedValue(idleStatus)
    mocks.getCycleHistory.mockResolvedValue({ runs: [], count: 0, limit: 10 })
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('shows the scheduler state and runs the daily cycle for every account', async () => {
    mocks.runDailyCycle.mockResolvedValue(cycleRun)
    const { onChanged } = renderCard()
    await ready()

    fireEvent.click(screen.getByRole('button', { name: /运行每日循环/ }))

    const region = await screen.findByRole('region', { name: /上次每日循环/ })
    expect(within(region).getByText('3 个账户:0 个估值,1 个调仓,1 个跳过,1 个失败')).toBeInTheDocument()
    expect(mocks.runDailyCycle).toHaveBeenCalledWith({})
    expect(onChanged).toHaveBeenCalled()
  })

  it('explains each account outcome of a cycle in words', async () => {
    mocks.getCycleStatus.mockResolvedValue({ ...idleStatus, last_run_at: cycleRun.ran_at, last_result: cycleRun })
    renderCard()

    const region = await screen.findByRole('region', { name: /上次每日循环/ })
    const traded = within(region).getByText('desk-us-1').closest('tr') as HTMLElement
    expect(within(traded).getByText('截至 2026-12-03')).toBeInTheDocument()
    expect(within(traded).getByText('成交 6 笔,1 笔被交易前风控拦下')).toBeInTheDocument()
    expect(within(traded).getByText('权益 256,000.00 · 回撤 1.16%')).toBeInTheDocument()
    expect(within(traded).getByText('风险降至目标的 88%')).toBeInTheDocument()
    expect(within(traded).getByText('按较早收盘价估值:TSLA')).toBeInTheDocument()
    expect(
      within(traded).getByText('已拦截 BUY 100 NVDA: max_single_weight:NVDA=0.2700>0.2500')
    ).toBeInTheDocument()
    expect(within(region).getByText('没有持仓拿到新的收盘价。')).toBeInTheDocument()
    expect(within(region).getByText('委托已暂停。')).toBeInTheDocument()
    // The scheduler line and the summary both stay on screen for the last stored run.
    expect(screen.getByText('上次循环 2026-12-03 16:00:00 · 截至 2026-12-03')).toBeInTheDocument()
  })

  it('names a build triggered by a saved mandate, and not one run on schedule', async () => {
    mocks.getCycleStatus.mockResolvedValue({
      ...idleStatus,
      last_run_at: cycleRun.ran_at,
      last_result: {
        ...cycleRun,
        accounts: [
          report({
            account_id: 'desk-scheduled',
            status: 'rebalanced',
            rebalance_due: true,
            rebalance_trigger: 'schedule',
            fills: 2,
          }),
          report({
            account_id: 'desk-saved',
            status: 'rebalanced',
            rebalance_due: true,
            rebalance_trigger: 'mandate_saved',
            fills: 4,
          }),
        ],
        summary: { total: 2, marked: 0, rebalanced: 2, skipped: 0, failed: 0 },
      },
    })
    renderCard()

    const region = await screen.findByRole('region', { name: /上次每日循环/ })
    const notes = within(region).getAllByText(
      '为对齐刚保存的委托而建仓,不在委托的调仓计划内。'
    )
    expect(notes).toHaveLength(1)
    expect(notes[0]?.closest('tr')).toHaveTextContent('desk-saved')
  })

  it('says that a saved mandate is built at the next daily cycle', async () => {
    renderCard()

    expect(
      await screen.findByText('保存委托后,下一次每日循环会让账户按它调仓;之后按委托的时间表运行。')
    ).toBeInTheDocument()
  })

  it('states what the daily cycle and the live mark do in Chinese', async () => {
    renderCard()
    await ready()

    expect(
      screen.getByText(
        '每日循环按最新收盘价为每个有委托的账户估值,并在委托的时间表上、或委托保存之后,按新算出的信号调仓。只有模拟成交,不会发出真实订单。'
      )
    ).toBeInTheDocument()
    expect(
      screen.getByText('按最新公布的收盘价为每只持仓估值并记下快照。快照记在最新收盘价所在的交易日。')
    ).toBeInTheDocument()
  })

  it('limits a run to the selected account when asked', async () => {
    mocks.runDailyCycle.mockResolvedValue({
      ...cycleRun,
      accounts: cycleRun.accounts.slice(0, 1),
      summary: { total: 1, marked: 0, rebalanced: 1, skipped: 0, failed: 0 },
    })
    renderCard()
    await ready()

    fireEvent.click(screen.getByRole('button', { name: /只运行本账户/ }))

    expect(await screen.findByText('1 个账户:0 个估值,1 个调仓,0 个跳过,0 个失败')).toBeInTheDocument()
    expect(mocks.runDailyCycle).toHaveBeenCalledWith({ account_id: 'desk-us-1' })
  })

  it('surfaces a failed run through the shared error surface', async () => {
    mocks.runDailyCycle.mockRejectedValue(new Error('A daily cycle is already running'))
    renderCard()
    await ready()

    fireEvent.click(screen.getByRole('button', { name: /运行每日循环/ }))

    expect(await screen.findByRole('alert')).toHaveTextContent('A daily cycle is already running')
  })

  it('marks the account at the latest close and names holdings valued from an older one', async () => {
    mocks.markToMarketLive.mockResolvedValue(liveMark)
    const { onChanged } = renderCard()
    await ready()

    fireEvent.click(screen.getByRole('button', { name: '按最新收盘价估值' }))

    expect(await screen.findByText('已按 2026-12-02 估值 · 权益 256,000.00 · 回撤 1.16%')).toBeInTheDocument()
    expect(screen.getByText('按较早收盘价估值:MSFT(2026-12-01)')).toBeInTheDocument()
    expect(mocks.markToMarketLive).toHaveBeenCalledWith('desk-us-1', {})
    expect(onChanged).toHaveBeenCalled()
  })

  it('says when the scheduler is off', async () => {
    mocks.getCycleStatus.mockResolvedValue({
      ...idleStatus,
      scheduler: { enabled: false, time: '16:00', next_run_at: null },
    })
    renderCard()

    expect(
      await screen.findByText('定时运行已关闭,每日循环只在本页手动启动时运行。')
    ).toBeInTheDocument()
  })

  it('keeps the card usable and reports when the scheduler status cannot be loaded', async () => {
    mocks.getCycleStatus.mockRejectedValue(new Error('status endpoint down'))
    renderCard()

    expect(await screen.findByText('定时运行状态读取失败:status endpoint down')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /保存委托/ })).toBeInTheDocument()
  })

  it('disables the run buttons while a scheduled cycle is in flight', async () => {
    mocks.getCycleStatus.mockResolvedValue({ ...idleStatus, running: true })
    renderCard()

    expect(await screen.findByText('每日循环正在运行。')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /运行每日循环/ })).toBeDisabled()
    expect(screen.getByRole('button', { name: /只运行本账户/ })).toBeDisabled()
  })

  it('re-reads the scheduler status once a minute while the tab is visible', async () => {
    // Only the interval is faked: promises keep running, so the mount-time fetch settles.
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const restore = stubVisibility('visible')
    try {
      renderCard()
      await act(async () => {})
      expect(mocks.getCycleStatus).toHaveBeenCalledTimes(1)

      act(() => {
        vi.advanceTimersByTime(STATUS_POLL_MS)
      })
      expect(mocks.getCycleStatus).toHaveBeenCalledTimes(2)

      // A hidden tab is not polled.
      stubVisibility('hidden')
      act(() => {
        vi.advanceTimersByTime(STATUS_POLL_MS)
      })
      expect(mocks.getCycleStatus).toHaveBeenCalledTimes(2)
    } finally {
      restore()
    }
  })

  it('saves a mandate for the selected account and then shows it as active', async () => {
    echoMandate()
    const { onChanged } = renderCard()
    await ready()
    expect(screen.getByText('没有交易委托,每日循环不会动这个账户。')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('委托的股票池'), { target: { value: 'us_core_leaders' } })
    fireEvent.click(screen.getByRole('button', { name: /保存委托/ }))

    await waitFor(() => expect(mocks.setMandate).toHaveBeenCalledWith('desk-us-1', savedMandate))
    expect(onChanged).toHaveBeenCalled()
    expect(await screen.findByText('委托生效中 · 每月调仓,3 个策略。')).toBeInTheDocument()
  })

  it('can pause a mandate while keeping its settings', async () => {
    echoMandate()
    renderCard(detailWith(savedMandate))
    await screen.findByText('委托生效中 · 每月调仓,3 个策略。')

    fireEvent.click(screen.getByLabelText('启用委托'))
    fireEvent.click(screen.getByRole('button', { name: /保存委托/ }))

    await waitFor(() =>
      expect(mocks.setMandate).toHaveBeenCalledWith('desk-us-1', { ...savedMandate, enabled: false })
    )
    expect(await screen.findByText('委托已暂停,每日循环会跳过这个账户。')).toBeInTheDocument()
  })

  it('saves the capital fit switch with the mandate, and shows it as the server stored it', async () => {
    echoMandate()
    renderCard()
    await ready()
    expect(screen.getByLabelText('委托也按资金适配目标')).toBeChecked()

    fireEvent.change(screen.getByLabelText('委托的股票池'), { target: { value: 'us_core_leaders' } })
    fireEvent.click(screen.getByLabelText('委托也按资金适配目标'))
    fireEvent.click(screen.getByRole('button', { name: /保存委托/ }))

    await waitFor(() =>
      expect(mocks.setMandate).toHaveBeenCalledWith('desk-us-1', { ...savedMandate, fit_target_to_capital: false })
    )
    expect(await screen.findByLabelText('委托也按资金适配目标')).not.toBeChecked()
  })

  it('shows the capital fit switch on for a stored mandate that asks for it', async () => {
    renderCard(detailWith({ ...savedMandate, fit_target_to_capital: true }))

    expect(await screen.findByLabelText('委托也按资金适配目标')).toBeChecked()
  })

  it('shows the capital fit switch off for a stored mandate that turned it off', async () => {
    renderCard(detailWith({ ...savedMandate, fit_target_to_capital: false }))

    expect(await screen.findByLabelText('委托也按资金适配目标')).not.toBeChecked()
  })

  it('shows the capital fit switch as the desk default for a mandate stored before it existed', async () => {
    // A mandate stored before the capital fit existed: no switch on the row.
    const { fit_target_to_capital, ...beforeTheSwitch } = savedMandate
    renderCard(detailWith(beforeTheSwitch))

    expect(await screen.findByLabelText('委托也按资金适配目标')).toBeChecked()
  })

  it('switches to a typed-in symbol list and shows what the server stored', async () => {
    echoMandate()
    renderCard()
    await ready()

    fireEvent.click(screen.getByLabelText('自定义代码'))
    fireEvent.change(screen.getByLabelText('委托的代码'), { target: { value: ' aapl, msft ' } })
    fireEvent.click(screen.getByRole('button', { name: /保存委托/ }))

    await waitFor(() =>
      expect(mocks.setMandate).toHaveBeenCalledWith(
        'desk-us-1',
        expect.objectContaining({ universe: null, symbols: ['AAPL', 'MSFT'] })
      )
    )
    expect(await screen.findByText('委托生效中 · 每月调仓,3 个策略。')).toBeInTheDocument()
    expect(screen.getByLabelText('委托的代码')).toHaveValue('AAPL, MSFT')
  })

  it('rejects an invalid mandate locally and never calls the API', async () => {
    renderCard()
    await ready()

    fireEvent.change(screen.getByLabelText('委托的股票池'), { target: { value: 'us_core_leaders' } })
    fireEvent.change(screen.getByLabelText('硬回撤线'), { target: { value: '0.10' } })
    fireEvent.click(screen.getByRole('button', { name: /保存委托/ }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      '硬回撤线必须高于软回撤线。'
    )
    expect(mocks.setMandate).not.toHaveBeenCalled()
  })

  it('removes a stored mandate', async () => {
    mocks.deleteMandate.mockResolvedValue({ account_id: 'desk-us-1', mandate: null, deleted: true })
    const { onChanged } = renderCard(detailWith(savedMandate))
    await screen.findByText('委托生效中 · 每月调仓,3 个策略。')

    fireEvent.click(screen.getByRole('button', { name: /删除委托/ }))

    await waitFor(() => expect(mocks.deleteMandate).toHaveBeenCalledWith('desk-us-1'))
    expect(onChanged).toHaveBeenCalled()
    expect(await screen.findByText('没有交易委托,每日循环不会动这个账户。')).toBeInTheDocument()
  })

  it('offers only universes of the account market and allocators that need no fixed weights', async () => {
    renderCard()
    await ready()

    expect(optionValues(screen.getByLabelText('委托的股票池'))).toEqual(['', 'us_core_leaders'])
    expect(optionValues(screen.getByLabelText('资金分配方式'))).toEqual([
      'equal',
      'inv_vol',
      'risk_parity',
      'hrp',
    ])
  })

  it('offers the index universes to an account of their market and states what they are before saving', async () => {
    echoMandate()
    renderCard({ ...detailWith(null), account: { ...account, account_id: 'desk-cn-1', market: 'cn' } })
    await ready()

    const picker = screen.getByLabelText('委托的股票池')
    expect(optionValues(picker)).toEqual(['', 'cn_leaders', 'cn_csi300_index'])
    // Nothing is selected yet, so there is nothing to explain.
    expect(picker.getAttribute('aria-describedby')).toBeNull()

    fireEvent.change(picker, { target: { value: 'cn_csi300_index' } })
    const hint = document.getElementById('md-universe-hint')
    expect(hint).toHaveTextContent('The published members of the CSI 300.')
    expect(hint).toHaveTextContent('Latest published index membership, not point-in-time.')
    expect(picker.getAttribute('aria-describedby')).toBe('md-universe-hint')

    fireEvent.click(screen.getByRole('button', { name: /保存委托/ }))

    await waitFor(() =>
      expect(mocks.setMandate).toHaveBeenCalledWith(
        'desk-cn-1',
        expect.objectContaining({ universe: 'cn_csi300_index', symbols: [] })
      )
    )
  })

  it('surfaces applied corporate actions and feed outages in cycle reports and live marks', async () => {
    mocks.getCycleStatus.mockResolvedValue({
      ...idleStatus,
      last_run_at: '2026-12-03T16:00:00',
      last_result: {
        ran_at: '2026-12-03T16:00:00',
        as_of: '2026-12-03',
        accounts: [
          report({
            account_id: 'desk-split',
            corporate_actions: [
              {
                symbol: 'NVDA',
                ex_date: '2026-12-03',
                action_type: 'split',
                value: 10,
                share_delta: 90,
                cash_delta: 0,
              },
            ],
          }),
          report({
            account_id: 'desk-outage',
            corporate_actions_unavailable: true,
          }),
        ],
        summary: { total: 2, marked: 2, rebalanced: 0, skipped: 0, failed: 0 },
      },
    })
    const liveMarkRes: LiveMarkResponse = {
      account_id: 'desk-us-1',
      as_of: '2026-12-03',
      equity: 256000,
      cash: 151000,
      market_value: 105000,
      drawdown: 0.0077,
      daily_return: 0.004,
      positions_count: 2,
      turnover: 0,
      prices: { AAPL: 210, MSFT: 505 },
      mark_dates: { AAPL: '2026-12-03', MSFT: '2026-12-03' },
      stale_symbols: [],
      corporate_actions: [
        {
          symbol: 'AAPL',
          ex_date: '2026-12-03',
          action_type: 'dividend',
          value: 0.25,
          share_delta: 0,
          cash_delta: 125,
        },
      ],
    }
    mocks.markToMarketLive.mockResolvedValue(liveMarkRes)
    renderCard()

    expect(
      await screen.findByText(/公司行为:NVDA 拆股 10 倍\(\+90 股\)/)
    ).toBeInTheDocument()
    expect(screen.getByText('本次循环公司行为数据读取失败。')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '按最新收盘价估值' }))
    expect(
      await screen.findByText(/公司行为:AAPL 每股分红 0.2500/)
    ).toBeInTheDocument()
  })

  it('lists recent persisted cycle runs and lets the operator inspect an older report', async () => {
    const olderResult: PaperCycleResult = {
      ran_at: '2026-12-02T16:00:00',
      as_of: '2026-12-02',
      accounts: [report({ account_id: 'desk-older', status: 'marked', as_of: '2026-12-02' })],
      summary: { total: 1, marked: 1, rebalanced: 0, skipped: 0, failed: 0 },
    }
    const runs: PaperCycleRunRecord[] = [
      {
        run_id: 'cyc-latest',
        ran_at: cycleRun.ran_at,
        as_of: cycleRun.as_of,
        trigger_source: 'manual',
        account_filter: null,
        duration_ms: 1460,
        summary: cycleRun.summary,
        error: null,
        result: cycleRun,
      },
      {
        run_id: 'cyc-older',
        ran_at: olderResult.ran_at,
        as_of: olderResult.as_of,
        trigger_source: 'scheduled',
        account_filter: null,
        duration_ms: 620,
        summary: olderResult.summary,
        error: null,
        result: olderResult,
      },
    ]
    mocks.getCycleStatus.mockResolvedValue({
      ...idleStatus,
      last_run_at: cycleRun.ran_at,
      last_result: cycleRun,
    })
    mocks.getCycleHistory.mockResolvedValue({ runs, count: 2, limit: 10 })

    renderCard()

    const table = await screen.findByRole('table', { name: '最近的每日循环' })
    expect(within(table).getByText('定时')).toBeInTheDocument()
    expect(within(table).getByText('1.5s')).toBeInTheDocument()
    expect(within(table).getByText('620ms')).toBeInTheDocument()

    // Inspect the older run and confirm the report switches cleanly.
    const inspectButtons = within(table).getAllByRole('button', { name: '查看' })
    fireEvent.click(inspectButtons[1]!)

    const selectedRegion = await screen.findByRole('region', { name: '选中的每日循环报告' })
    expect(within(selectedRegion).getByText('desk-older')).toBeInTheDocument()
    expect(
      within(selectedRegion).getByText('选中的循环 2026-12-02 16:00:00 · 截至 2026-12-02')
    ).toBeInTheDocument()

    // Clicking "回到最新一次" returns to the latest cycle report.
    fireEvent.click(screen.getByRole('button', { name: '回到最新一次' }))
    expect(await screen.findByRole('region', { name: '上次每日循环报告' })).toBeInTheDocument()
  })

  it('stays usable when cycle audit history cannot be loaded', async () => {
    mocks.getCycleHistory.mockRejectedValue(new Error('history store offline'))
    renderCard()

    expect(
      await screen.findByText('循环历史读取失败:history store offline')
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /运行每日循环/ })).toBeEnabled()
  })

  it('locks mandate editor inputs while a write is in flight', async () => {
    renderCard(detailWith(savedMandate), true)
    await ready()

    expect(screen.getByLabelText('委托的股票池')).toBeDisabled()
    expect(screen.getByLabelText('目标波动率(年化)')).toBeDisabled()
    expect(screen.getByLabelText('启用委托')).toBeDisabled()
    expect(screen.getByRole('button', { name: /保存委托/ })).toBeDisabled()
  })
})
