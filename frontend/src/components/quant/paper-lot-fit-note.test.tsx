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
import type { PaperLotFit } from '@/lib/lot-fit'
import { CycleReport } from './CycleReport'
import { PaperLotFitNote } from './PaperLotFitNote'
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

// A desk too small for a wide book: 100,000 of equity, lots of 100 shares.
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

// The reading of a 300-name target at that equity, as the backend writes it.
const HELD_BACK: PaperLotFit = {
  fit_share: 0.95,
  lot_size: 100,
  equity: 100_000,
  target_names: 300,
  target_gross: 0.8619,
  below_lot_names: 282,
  below_lot_weight: 0.5004,
  capital_full_fit: 718_488_372.09,
  capital_fit_share: 4_051_014.81,
}

const CASH_ALONE: PaperLotFit = {
  fit_share: 0.95,
  lot_size: 100,
  equity: 100_000,
  target_names: 0,
  target_gross: 0,
  below_lot_names: 0,
  below_lot_weight: 0,
  capital_full_fit: 0,
  capital_fit_share: 0,
}

const NOTHING_HELD_BACK: PaperLotFit = { ...HELD_BACK, below_lot_names: 0, below_lot_weight: 0 }

function rebalanceResponse(lotFit: PaperLotFit | null | undefined): OMSRebalanceResponse {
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
    lot_fit: lotFit,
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
const lotNote = () => screen.queryByRole('note', { name: 'Lot fit at the last rebalance' })
const anyLotLine = /Lots kept|No name carried a target weight/

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('PaperLotFitNote', () => {
  it('stays hidden without a reading it can read', () => {
    const { container, rerender } = render(<PaperLotFitNote lotFit={null} />)
    expect(container.firstChild).toBeNull()

    for (const absent of [undefined, {}, { ...HELD_BACK, below_lot_weight: '0.5004' }]) {
      rerender(<PaperLotFitNote lotFit={absent} />)
      expect(container.firstChild).toBeNull()
    }
  })

  it('stays hidden while lots kept no target name out', () => {
    const { container } = render(<PaperLotFitNote lotFit={NOTHING_HELD_BACK} />)
    expect(container.firstChild).toBeNull()
  })

  it('states what the lots kept out of the book, at what lot size and equity', () => {
    render(<PaperLotFitNote lotFit={HELD_BACK} />)

    const note = screen.getByRole('note', { name: 'Lot fit at the last rebalance' })
    expect(note.textContent).toContain('Lot Fit · lots of 100 shares · 282 of 300 target names below one lot')
    expect(note.textContent).toContain(
      'Their target weight, 50.04% of equity, stayed in cash: a target worth less than one lot buys no shares.'
    )
    expect(note.textContent).toContain(
      'With about 4,051,015 of equity, lots would have kept under 5% of the target weight out; this rebalance was planned at 100,000.'
    )
  })

  it('states a target of cash alone', () => {
    render(<PaperLotFitNote lotFit={CASH_ALONE} />)

    const note = screen.getByRole('note', { name: 'Lot fit at the last rebalance' })
    expect(note.textContent).toContain('All-cash Target')
    expect(note.textContent).toContain('No name carried a target weight, so nothing was bought.')
  })
})

describe('CycleReport', () => {
  it('states in the account row what the lots kept out of the book', () => {
    render(<CycleReport result={cycleResult({ ...REBALANCED, lot_fit: HELD_BACK })} />)

    expect(
      screen.getByText('Lots kept 282 of 300 target names out of the book; 50.04% of equity stayed in cash.')
    ).toBeTruthy()
  })

  it('states a target of cash alone at the rebalance', () => {
    render(<CycleReport result={cycleResult({ ...REBALANCED, lot_fit: CASH_ALONE })} />)

    expect(
      screen.getByText('No name carried a target weight at this rebalance, so nothing was bought.')
    ).toBeTruthy()
  })

  it('states nothing about lots on a row that carries no reading to state', () => {
    const rows: Array<Partial<PaperCycleAccountReport>> = [
      // A cycle that only marked the account.
      {},
      // A row written before the reading existed.
      { ...REBALANCED, lot_fit: undefined },
      // Nothing was measured at that rebalance.
      { ...REBALANCED, lot_fit: null },
      // Lots kept no target name out.
      { ...REBALANCED, lot_fit: NOTHING_HELD_BACK },
      // A reading that does not read.
      { ...REBALANCED, lot_fit: { ...HELD_BACK, equity: 0 } },
    ]
    for (const overrides of rows) {
      const { container, unmount } = render(<CycleReport result={cycleResult(overrides)} />)
      expect(screen.queryByText(anyLotLine)).toBeNull()
      // Nor an empty line left where it would have stood.
      const emptyLines = [...container.querySelectorAll('li')].filter((line) => line.textContent === '')
      expect(emptyLines).toEqual([])
      unmount()
    }
  })
})

describe('PaperOMSPanel', () => {
  it('states what the lots kept out beside the status of the rebalance', async () => {
    stubDesk(rebalanceResponse(HELD_BACK))
    render(<PaperOMSPanel catalog={CATALOG} />)

    fireEvent.click(await screen.findByRole('button', { name: /execute signal rebalance/i }))

    const note = await screen.findByRole('note', { name: 'Lot fit at the last rebalance' })
    expect(note.textContent).toContain('282 of 300 target names below one lot')
    expect(note.textContent).toContain('50.04% of equity, stayed in cash')
  })

  it('states nothing about lots after a rebalance whose response predates the reading', async () => {
    stubDesk(rebalanceResponse(undefined))
    render(<PaperOMSPanel catalog={CATALOG} />)

    fireEvent.click(await screen.findByRole('button', { name: /execute signal rebalance/i }))

    await screen.findByText(/Rebalance reb-cn-4:/)
    await waitFor(() => expect(QUANT_API.rebalanceAccount).toHaveBeenCalledTimes(1))
    expect(lotNote()).toBeNull()
  })
})
