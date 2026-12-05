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
import type { PaperCapitalFit } from '@/lib/capital-fit'
import type { PaperLotFit } from '@/lib/lot-fit'
import { CycleReport } from './CycleReport'
import { PaperCapitalFitNote } from './CapitalFitNote'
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

// The reading of a 300-name target fitted at that equity, as the backend writes it: the
// 23 names the desk could hold in lots, scaled up to the weight the whole target asked for.
const FITTED: PaperCapitalFit = {
  equity: 100_000,
  lot_size: 100,
  target_names: 300,
  kept_names: 23,
  target_gross: 0.861865,
  kept_weight: 0.468289,
  gross: 0.861865,
  scale: 1.840455,
  capped_names: 0,
  max_weight: 0.25,
}

// The lot-fit reading taken after that fit: the fitted book leaves no name below one lot.
const FIT_BOOK: PaperLotFit = {
  fit_share: 0.95,
  lot_size: 100,
  equity: 100_000,
  target_names: 23,
  target_gross: 0.861865,
  below_lot_names: 0,
  below_lot_weight: 0,
  capital_full_fit: 0,
  capital_fit_share: 0,
}

// The fit kept no name: each one needed more of the equity than the cap allows, so the
// fitted book was cash alone and the lot-fit reading has no target to measure.
const NOTHING_KEPT: PaperCapitalFit = { ...FITTED, kept_names: 0, kept_weight: 0, gross: 0, scale: 0 }

const CASH_ALONE: PaperCapitalFit = {
  ...FITTED,
  target_names: 0,
  kept_names: 0,
  target_gross: 0,
  kept_weight: 0,
  gross: 0,
  scale: 0,
}

// A target of cash alone, as the lot reading states it once the fit has kept no name.
const NO_TARGET: PaperLotFit = { ...FIT_BOOK, target_names: 0, target_gross: 0 }

function rebalanceResponse(capitalFit: PaperCapitalFit | null | undefined): OMSRebalanceResponse {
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
    lot_fit: FIT_BOOK,
    capital_fit: capitalFit,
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

const REBALANCED: Partial<PaperCycleAccountReport> = { status: 'rebalanced', rebalance_due: true, fills: 23 }
const KEPT_LINE =
  "The capital fit kept 23 of 300 target names and scaled them up by 1.84 to 86.19% of equity; the kept names carried 54.33% of the target's weight."
const NONE_LINE =
  'The capital fit kept none of the 300 target names: none could be held in lots at this equity, so the fitted book was cash alone.'
const fitNote = () => screen.queryByRole('note', { name: 'Capital fit at the last rebalance' })
const rowLines = () => screen.getAllByRole('listitem').map((line) => line.textContent)

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('PaperCapitalFitNote', () => {
  it('stays hidden without a reading it can read', () => {
    const { container, rerender } = render(<PaperCapitalFitNote capitalFit={null} />)
    expect(container.firstChild).toBeNull()

    const absent: unknown[] = [undefined, {}, { ...FITTED, scale: '1.840455' }, { ...FITTED, equity: 0 }]
    for (const value of absent) {
      rerender(<PaperCapitalFitNote capitalFit={value} />)
      expect(container.firstChild).toBeNull()
    }
  })

  it('stays hidden for a target of cash alone', () => {
    // Nothing was fitted, so nothing is stated about the fit.
    const { container } = render(<PaperCapitalFitNote capitalFit={CASH_ALONE} />)

    expect(container.firstChild).toBeNull()
  })

  it('states what the fit kept of the target, at what lot size', () => {
    render(<PaperCapitalFitNote capitalFit={FITTED} />)

    expect(screen.getByRole('note', { name: 'Capital fit at the last rebalance' }).textContent).toContain(
      'Capital Fit · lots of 100 shares · 23 of 300 target names kept'
    )
    expect(fitNote()?.textContent).toContain(
      "The kept names carried 54.33% of the target's weight and were scaled up by 1.84, to 86.19% of equity."
    )
    expect(fitNote()?.textContent).toContain('No kept name was cut to the cap of 25.00% of equity.')
  })

  it('states a rebalance that kept no name', () => {
    render(<PaperCapitalFitNote capitalFit={NOTHING_KEPT} />)

    expect(fitNote()?.textContent).toContain('Capital Fit · lots of 100 shares · 0 of 300 target names kept')
    expect(fitNote()?.textContent).toContain(
      'No target name could be held in lots at this equity, so the fitted book is cash alone.'
    )
  })
})

describe('CycleReport', () => {
  it('states in the account row what the fit kept of the target', () => {
    render(<CycleReport result={cycleResult({ ...REBALANCED, capital_fit: FITTED, lot_fit: FIT_BOOK })} />)

    expect(screen.getByText(KEPT_LINE)).toBeTruthy()
  })

  it('states the fit before the lot reading when it kept no name', () => {
    // The fit ran before the lot reading was taken, and its line says why nothing was bought.
    render(
      <CycleReport result={cycleResult({ ...REBALANCED, capital_fit: NOTHING_KEPT, lot_fit: NO_TARGET })} />
    )

    const lines = rowLines()
    expect(lines).toContain(NONE_LINE)
    expect(lines).toContain('No name carried a target weight at this rebalance, so nothing was bought.')
    expect(lines.indexOf(NONE_LINE)).toBeLessThan(
      lines.indexOf('No name carried a target weight at this rebalance, so nothing was bought.')
    )
  })

  it('states nothing about the fit on a row that carries no reading to state', () => {
    const rows: Array<Partial<PaperCycleAccountReport>> = [
      // A cycle that only marked the account.
      {},
      // A row written before the reading existed.
      { ...REBALANCED, capital_fit: undefined },
      // The fit did not run at that rebalance.
      { ...REBALANCED, capital_fit: null },
      // The target was cash alone, so nothing was fitted.
      { ...REBALANCED, capital_fit: CASH_ALONE, lot_fit: NO_TARGET },
      // A reading that does not read.
      { ...REBALANCED, capital_fit: { ...FITTED, equity: 0 } },
    ]
    for (const overrides of rows) {
      const { container, unmount } = render(<CycleReport result={cycleResult(overrides)} />)
      expect(screen.queryByText(/capital fit/i)).toBeNull()
      // Nor an empty line left where it would have stood.
      const emptyLines = [...container.querySelectorAll('li')].filter((line) => line.textContent === '')
      expect(emptyLines).toEqual([])
      unmount()
    }
  })
})

describe('PaperOMSPanel', () => {
  // One rebalance from the desk's form, once the panel is idle again after the last one.
  const execute = async () => {
    const button = await screen.findByRole('button', { name: /execute signal rebalance/i })
    await waitFor(() => expect(button).toBeEnabled())
    fireEvent.click(button)
  }

  it('states what the fit kept beside the status of the rebalance', async () => {
    stubDesk(rebalanceResponse(FITTED))
    render(<PaperOMSPanel catalog={CATALOG} />)

    await execute()

    const note = await screen.findByRole('note', { name: 'Capital fit at the last rebalance' })
    expect(note.textContent).toContain('23 of 300 target names kept')
    expect(note.textContent).toContain("54.33% of the target's weight and were scaled up by 1.84")
  })

  it('states nothing about the fit after a rebalance whose response carries no reading', async () => {
    stubDesk(rebalanceResponse(undefined))
    render(<PaperOMSPanel catalog={CATALOG} />)

    await execute()

    await screen.findByText(/Rebalance reb-cn-4:/)
    await waitFor(() => expect(QUANT_API.rebalanceAccount).toHaveBeenCalledTimes(1))
    expect(fitNote()).toBeNull()
  })

  it('sends the switch of the manual rebalance as the form holds it', async () => {
    stubDesk(rebalanceResponse(undefined))
    render(<PaperOMSPanel catalog={CATALOG} />)

    // Off, a rebalance plans on the target it was given, as every one did before the rule.
    const fitSwitch = await screen.findByRole('checkbox', { name: 'Fit target to capital' })
    expect(fitSwitch).not.toBeChecked()
    await execute()
    await waitFor(() => expect(QUANT_API.rebalanceAccount).toHaveBeenCalledTimes(1))
    expect(QUANT_API.rebalanceAccount).toHaveBeenLastCalledWith(
      'cn-paper',
      expect.objectContaining({ fit_target_to_capital: false })
    )

    fireEvent.click(fitSwitch)
    await execute()
    await waitFor(() => expect(QUANT_API.rebalanceAccount).toHaveBeenCalledTimes(2))
    expect(QUANT_API.rebalanceAccount).toHaveBeenLastCalledWith(
      'cn-paper',
      expect.objectContaining({ fit_target_to_capital: true })
    )
  })
})
