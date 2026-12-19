// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  QUANT_API,
  type OMSAccount,
  type OMSAccountDetail,
  type OMSRebalanceResponse,
  type PaperCycleAccountReport,
  type PaperCycleResult,
  type QuantCatalog,
} from '@/lib/quant-api'
import type { PaperBlockedOrders } from '@/lib/blocked-orders'
import { CycleReport } from './CycleReport'
import { PaperBlockedOrdersNote } from './PaperBlockedOrdersNote'
import { PaperOMSPanel } from './PaperOMSPanel'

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
    cn_leaders: {
      id: 'cn_leaders',
      name: 'CN Large-Cap Leaders',
      market: 'cn',
      description: 'Two A-shares.',
      benchmark: '000001.SS',
      symbols: ['600000', '600036'],
      sectors: {},
    },
  },
}

const ACCOUNT: OMSAccount = {
  account_id: 'cn-paper',
  name: 'CN Paper Desk',
  market: 'cn',
  initial_cash: 100_000,
  cash: 100_000,
  equity: 100_000,
  peak_equity: 100_000,
  drawdown: 0,
  kill_switch_active: false,
  positions: [],
}

// A rebalance that laid aside three orders under the desk's minimum of 500.
const HELD_BACK: PaperBlockedOrders = {
  min_trade_notional: 500,
  total: 3,
  notional: 1234.56,
  orders: [
    { symbol: '600000', side: 'sell', shares: 100, notional: 300, reason: 'min_trade_notional' },
    { symbol: '000858', side: 'buy', shares: 40, notional: 480, reason: 'min_trade_notional' },
    { symbol: '600036', side: 'sell', shares: 130, notional: 454.56, reason: 'min_trade_notional' },
  ],
}

function rebalanceResponse(
  blockedOrders: PaperBlockedOrders | null | undefined
): OMSRebalanceResponse {
  return {
    rebalance_id: 'reb-cn-4',
    account: ACCOUNT,
    target_weights: {},
    planned_orders: [],
    fills: [],
    rejected: [],
    nav_snapshot: {
      account_id: 'cn-paper',
      as_of: '2026-12-04',
      equity: 100_000,
      cash: 100_000,
      market_value: 0,
      drawdown: 0,
      daily_return: null,
      positions_count: 0,
      turnover: 0,
    },
    signal_meta: null,
    blocked_orders: blockedOrders,
  }
}

// The desk and the endpoints the OMS panel reads when it opens.
function stubDesk(rebalance: OMSRebalanceResponse) {
  const detail: OMSAccountDetail = { account: ACCOUNT, orders: [], fills: [], nav_history: [], mandate: null }
  vi.spyOn(QUANT_API, 'listAccounts').mockResolvedValue({ accounts: [ACCOUNT] })
  vi.spyOn(QUANT_API, 'getAccountDetail').mockResolvedValue(detail)
  vi.spyOn(QUANT_API, 'rebalanceAccount').mockResolvedValue(rebalance)
  vi.spyOn(QUANT_API, 'getCycleStatus').mockResolvedValue({
    running: false,
    last_run_at: null,
    last_result: null,
    scheduler: { enabled: false, time: '16:15', next_run_at: null },
  })
  vi.spyOn(QUANT_API, 'getCycleHistory').mockResolvedValue({ runs: [], count: 0, limit: 20 })
  // The card states the failure on its own; nothing here depends on it.
  vi.spyOn(QUANT_API, 'getAccountPerformance').mockRejectedValue(new Error('not under test'))
}

function cycleResult(overrides: Partial<PaperCycleAccountReport>): PaperCycleResult {
  return {
    ran_at: '2026-12-04T16:00:00.123456',
    as_of: '2026-12-04',
    accounts: [
      {
        account_id: 'cn-paper',
        status: 'marked',
        as_of: '2026-12-04',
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
      },
    ],
    summary: { total: 1, marked: 1, rebalanced: 0, skipped: 0, failed: 0 },
  }
}

const REBALANCED: Partial<PaperCycleAccountReport> = { status: 'rebalanced', rebalance_due: true, fills: 13 }
const heldBackNote = () =>
  screen.queryByRole('note', { name: '上次调仓被拦下的订单' })
const anyHeldBackLine = /最小交易金额 [\d,.]+ 拦下|被拦下:/

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('PaperBlockedOrdersNote', () => {
  it('stays hidden without a block it can read', () => {
    const { container, rerender } = render(<PaperBlockedOrdersNote blockedOrders={null} />)
    expect(container.firstChild).toBeNull()

    const unreadable = [
      undefined,
      {},
      { ...HELD_BACK, notional: undefined },
      { ...HELD_BACK, total: 2 },
      { ...HELD_BACK, orders: [] },
    ]
    for (const block of unreadable) {
      rerender(<PaperBlockedOrdersNote blockedOrders={block} />)
      expect(container.firstChild).toBeNull()
    }
  })

  it('lists the orders the minimum trade amount held back and what they were worth', () => {
    render(<PaperBlockedOrdersNote blockedOrders={HELD_BACK} />)

    const note = screen.getByRole('note', { name: '上次调仓被拦下的订单' })
    expect(note.textContent).toContain(
      '被最小交易金额拦下的订单 · 3 笔(最小交易金额 500)'
    )
    expect(note.textContent).toContain('合计 1,234.56;每笔都低于最小交易金额')
    expect(note.textContent).toContain('卖出 100 股 600000 · 300.00')
    expect(note.textContent).toContain('买入 40 股 000858 · 480.00')
    expect(note.textContent).toContain('卖出 130 股 600036 · 454.56')
  })

  it('states how many of the orders it lists when the block lists a part of them', () => {
    render(<PaperBlockedOrdersNote blockedOrders={{ ...HELD_BACK, total: 25 }} />)

    const note = screen.getByRole('note', { name: '上次调仓被拦下的订单' })
    expect(note.textContent).toContain('共 25 笔,列出 3 笔,按金额从大到小。')
  })
})

describe('CycleReport', () => {
  it('states in the account row what the minimum trade amount held back, and each order', () => {
    render(<CycleReport result={cycleResult({ ...REBALANCED, blocked_orders: HELD_BACK })} />)

    expect(
      screen.getByText(
        '最小交易金额 500 拦下 3 笔订单,合计 1,234.56。'
      )
    ).toBeTruthy()
    expect(screen.getByText('被拦下:卖出 100 股 600000 · 300.00')).toBeTruthy()
    expect(screen.getByText('被拦下:买入 40 股 000858 · 480.00')).toBeTruthy()
  })

  it('states nothing about held-back orders on a row that carries no block to state', () => {
    const rows: Array<Partial<PaperCycleAccountReport>> = [
      // A cycle that only marked the account.
      {},
      // A row written before the reading existed.
      { ...REBALANCED, blocked_orders: undefined },
      // The minimum trade amount held nothing back.
      { ...REBALANCED, blocked_orders: null },
      // A block that does not read.
      { ...REBALANCED, blocked_orders: { ...HELD_BACK, total: 2 } },
    ]
    for (const overrides of rows) {
      const { container, unmount } = render(<CycleReport result={cycleResult(overrides)} />)
      expect(screen.queryByText(anyHeldBackLine)).toBeNull()
      // Nor an empty line left where it would have stood.
      const emptyLines = [...container.querySelectorAll('li')].filter((line) => line.textContent === '')
      expect(emptyLines).toEqual([])
      unmount()
    }
  })
})

describe('PaperOMSPanel', () => {
  it('lists the orders held back beside the status of the rebalance', async () => {
    stubDesk(rebalanceResponse(HELD_BACK))
    render(<PaperOMSPanel catalog={CATALOG} />)

    fireEvent.click(await screen.findByRole('button', { name: /按最新信号调仓/ }))

    const note = await screen.findByRole('note', { name: '上次调仓被拦下的订单' })
    expect(note.textContent).toContain('3 笔(最小交易金额 500)')
    expect(note.textContent).toContain('卖出 100 股 600000 · 300.00')
  })

  it('states nothing about held-back orders after a rebalance that states none', async () => {
    stubDesk(rebalanceResponse(null))
    render(<PaperOMSPanel catalog={CATALOG} />)

    fireEvent.click(await screen.findByRole('button', { name: /按最新信号调仓/ }))

    await screen.findByText(/Rebalance reb-cn-4:/)
    await waitFor(() => expect(QUANT_API.rebalanceAccount).toHaveBeenCalledTimes(1))
    expect(heldBackNote()).toBeNull()
  })

  it('states nothing about held-back orders after a rebalance whose response predates the reading', async () => {
    stubDesk(rebalanceResponse(undefined))
    render(<PaperOMSPanel catalog={CATALOG} />)

    fireEvent.click(await screen.findByRole('button', { name: /按最新信号调仓/ }))

    await screen.findByText(/Rebalance reb-cn-4:/)
    await waitFor(() => expect(QUANT_API.rebalanceAccount).toHaveBeenCalledTimes(1))
    expect(heldBackNote()).toBeNull()
  })
})

describe('PaperOMSPanel refusals', () => {
  it('states a failed request that carried no message in Chinese', async () => {
    vi.spyOn(QUANT_API, 'listAccounts').mockRejectedValue('gateway timeout')
    render(<PaperOMSPanel catalog={CATALOG} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('加载模拟盘账户失败')
  })
})
