import { describe, expect, it } from 'vitest'
import {
  MAX_CUSTOM_SYMBOLS,
  type PaperCycleResult,
  type PaperMandate,
  type PaperMandateRequest,
  type QuantCatalog,
} from '@/lib/quant-api'
import {
  cycleSummaryLine,
  describeCycleReason,
  formFromMandate,
  latestCycleResult,
  mandateRequestFromForm,
  mandateStatusLine,
  mandateUniverseOptions,
  schedulerLine,
  type MandateFormState,
} from './automation-format'

// Minimal cycle result: only the fields the helpers under test read.
const cycle: PaperCycleResult = {
  ran_at: '2026-12-03T16:00:00.123456',
  as_of: '2026-12-03',
  accounts: [],
  summary: { total: 0, marked: 0, rebalanced: 0, skipped: 0, failed: 0 },
}

const catalog: QuantCatalog = {
  factors: [],
  strategies: [
    { id: 'cross_sectional', name: 'Cross-Sectional Multi-Factor', family: 'cross_sectional', description: '' },
    { id: 'dual_momentum', name: 'Dual Momentum', family: 'time_series', description: '' },
    { id: 'defensive', name: 'Defensive Risk Parity / HRP', family: 'defensive', description: '' },
  ],
  allocation_methods: ['equal', 'inv_vol', 'risk_parity', 'hrp', 'static'],
  universes: {
    us_core_leaders: {
      id: 'us_core_leaders',
      name: 'US Large-Cap Cross-Sector Leaders',
      market: 'us',
      description: '',
      benchmark: '^GSPC',
      symbols: ['AAPL', 'MSFT'],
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
}

const storedMandate: PaperMandate = {
  enabled: true,
  universe: null,
  symbols: ['AAPL', 'MSFT'],
  period: '1y',
  strategies: ['defensive', 'dual_momentum'],
  allocation_method: 'hrp',
  rebalance_freq: 'weekly',
  regime_tilts: false,
  target_vol: 0.1,
  soft_drawdown: 0.05,
  hard_drawdown: 0.12,
  max_single_weight: 0.2,
  max_sector_weight: null,
  max_drawdown_kill_switch: 0.15,
  turnover_deadband: 0.01,
  selection_buffer: 0,
}

function withForm(overrides: Partial<MandateFormState>): MandateFormState {
  return { ...formFromMandate(null, catalog), universe: 'us_core_leaders', ...overrides }
}

/** The request built from a valid form; a rejection fails the test with its message. */
function requestOf(form: MandateFormState): PaperMandateRequest {
  const outcome = mandateRequestFromForm(form)
  if (!('request' in outcome)) throw new Error(`expected a request, got: ${outcome.error}`)
  return outcome.request
}

describe('mandate form state', () => {
  it('starts an account without a mandate from every catalog strategy and neutral defaults', () => {
    const form = formFromMandate(null, catalog)

    expect(form).toEqual({
      enabled: true,
      universeMode: 'preset',
      universe: '',
      symbols: '',
      period: '2y',
      strategies: ['cross_sectional', 'dual_momentum', 'defensive'],
      allocationMethod: 'risk_parity',
      rebalanceFreq: 'monthly',
      regimeTilts: true,
      targetVol: '0.12',
      softDrawdown: '0.10',
      hardDrawdown: '0.20',
      maxSingleWeight: '0.25',
      maxSectorWeight: '0.40',
      maxDrawdownKillSwitch: '0.20',
      turnoverDeadband: '0.005',
      selectionBuffer: '0',
      fitTargetToCapital: true,
    })
  })

  it('reflects a stored custom-symbol mandate, with an unset limit shown as an empty field', () => {
    // The mandate was stored before the capital fit existed: its switch reads as the
    // desk's default.
    const form = formFromMandate(storedMandate, catalog)

    expect(form).toMatchObject({
      universeMode: 'custom',
      universe: '',
      symbols: 'AAPL, MSFT',
      period: '1y',
      strategies: ['defensive', 'dual_momentum'],
      allocationMethod: 'hrp',
      rebalanceFreq: 'weekly',
      regimeTilts: false,
      targetVol: '0.1',
      softDrawdown: '0.05',
      hardDrawdown: '0.12',
      maxSingleWeight: '0.2',
      maxSectorWeight: '',
      maxDrawdownKillSwitch: '0.15',
      turnoverDeadband: '0.01',
      selectionBuffer: '0',
      fitTargetToCapital: true,
    })
  })
})

describe('mandateRequestFromForm', () => {
  it('round-trips a stored mandate into the same request the backend stores', () => {
    const result = mandateRequestFromForm(formFromMandate(storedMandate, catalog))

    expect(result).toEqual({
      request: {
        enabled: true,
        universe: null,
        symbols: ['AAPL', 'MSFT'],
        period: '1y',
        strategies: ['defensive', 'dual_momentum'],
        allocation_method: 'hrp',
        rebalance_freq: 'weekly',
        regime_tilts: false,
        target_vol: 0.1,
        soft_drawdown: 0.05,
        hard_drawdown: 0.12,
        max_single_weight: 0.2,
        max_sector_weight: null,
        max_drawdown_kill_switch: 0.15,
        turnover_deadband: 0.01,
        selection_buffer: 0,
        fit_target_to_capital: true,
      },
    })
  })

  it('sends the selection buffer as a mandate has it saved', () => {
    const saved: PaperMandate = { ...storedMandate, selection_buffer: 0.5 }
    expect(formFromMandate(saved, catalog).selectionBuffer).toBe('0.5')
    expect(requestOf(formFromMandate(saved, catalog)).selection_buffer).toBe(0.5)

    // A form that started from no mandate names none: the plain top-k.
    expect(requestOf(withForm({})).selection_buffer).toBe(0)
  })

  it('reads a mandate stored before the buffer existed as none, and sends none', () => {
    const { selection_buffer: _left, ...older } = { ...storedMandate }
    const request = requestOf(formFromMandate((older as PaperMandate), catalog))

    expect(formFromMandate(older as PaperMandate, catalog).selectionBuffer).toBe('0')
    expect(request.selection_buffer).toBe(0)
  })

  it.each(['-0.1', '1.5'])('refuses a selection buffer of %s before sending', (text) => {
    const outcome = mandateRequestFromForm(withForm({ selectionBuffer: text }))

    expect(outcome).toEqual({ error: 'Selection buffer must be between 0 and 1.' })
  })

  it('refuses a selection buffer that is not a number', () => {
    expect(mandateRequestFromForm(withForm({ selectionBuffer: 'ten' }))).toEqual({
      error: 'Selection buffer must be a number.',
    })
  })

  it('sends the capital fit as a mandate has it saved', () => {
    const savedOn: PaperMandate = { ...storedMandate, fit_target_to_capital: true }
    const savedOff: PaperMandate = { ...storedMandate, fit_target_to_capital: false }

    expect(formFromMandate(savedOn, catalog).fitTargetToCapital).toBe(true)
    expect(requestOf(formFromMandate(savedOn, catalog)).fit_target_to_capital).toBe(true)
    expect(formFromMandate(savedOff, catalog).fitTargetToCapital).toBe(false)
    expect(requestOf(formFromMandate(savedOff, catalog)).fit_target_to_capital).toBe(false)
    // A form that started from no mandate asks for the fit, as the desk does.
    expect(requestOf(withForm({})).fit_target_to_capital).toBe(true)
    // Unticked on that form, the switch reaches the request.
    expect(requestOf(withForm({ fitTargetToCapital: false })).fit_target_to_capital).toBe(false)
  })

  it('sends a preset universe with an empty symbol list', () => {
    const request = requestOf(withForm({}))

    expect(request.universe).toBe('us_core_leaders')
    expect(request.symbols).toEqual([])
  })

  it('normalizes a free-text symbol list and clears the preset universe', () => {
    const request = requestOf(
      withForm({ universeMode: 'custom', symbols: ' aapl, msft  600519 ' })
    )

    expect(request.universe).toBeNull()
    expect(request.symbols).toEqual(['AAPL', 'MSFT', '600519'])
  })

  it('treats two empty drawdown fields as switching graded de-risking off', () => {
    const request = requestOf(withForm({ softDrawdown: '', hardDrawdown: '' }))

    expect(request.soft_drawdown).toBeNull()
    expect(request.hard_drawdown).toBeNull()
  })

  const REJECTED: ReadonlyArray<[string, Partial<MandateFormState>, string]> = [
    ['a non-numeric volatility', { targetVol: 'twelve' }, 'Target volatility must be a number.'],
    ['a blank required weight', { maxSingleWeight: '' }, 'Max single weight is required.'],
    ['only one drawdown threshold', { hardDrawdown: '' }, 'Soft and hard drawdown are set together.'],
    ['a hard threshold at or below the soft one', { hardDrawdown: '0.10' }, 'Hard drawdown must be greater than soft drawdown.'],
    ['no strategy sleeve', { strategies: [] }, 'Select at least one strategy sleeve.'],
    ['an empty custom symbol list', { universeMode: 'custom', symbols: ' , ' }, 'Enter at least one symbol.'],
    [
      'an over-long custom symbol list',
      { universeMode: 'custom', symbols: Array.from({ length: MAX_CUSTOM_SYMBOLS + 1 }, (_, i) => `S${i}`).join(',') },
      `Custom symbol lists are capped at ${MAX_CUSTOM_SYMBOLS} tickers.`,
    ],
  ]

  it.each(REJECTED)('rejects %s before any request is built', (_label, overrides, message) => {
    expect(mandateRequestFromForm(withForm(overrides))).toEqual({ error: message })
  })
})

describe('automation view formatters', () => {
  it('offers only the account market universes and keeps a stored universe selectable', () => {
    const ids = (market: string, current: string | null) =>
      mandateUniverseOptions(catalog, market, current).map((u) => u.id)

    expect(ids('us', null)).toEqual(['us_core_leaders'])
    expect(ids('cn', null)).toEqual(['cn_leaders'])
    // A stored mandate that no longer matches the account must stay visible, not vanish.
    expect(ids('us', 'cn_leaders')).toEqual(['us_core_leaders', 'cn_leaders'])
  })

  it('explains cycle outcome codes and passes unknown ones through', () => {
    expect(describeCycleReason(null)).toBe('')
    expect(describeCycleReason('no_fresh_marks')).toBe('No fresh market mark for any holding.')
    expect(describeCycleReason('some_future_code')).toBe('some_future_code')
  })

  it('summarises a cycle and the scheduler in one line each', () => {
    expect(cycleSummaryLine({ total: 3, marked: 1, rebalanced: 1, skipped: 0, failed: 1 })).toBe(
      '3 accounts: 1 marked, 1 rebalanced, 0 skipped, 1 failed'
    )
    expect(schedulerLine({ enabled: true, time: '16:00', next_run_at: '2026-12-04T16:00:00' })).toBe(
      'Scheduled daily at 16:00 · next run 2026-12-04T16:00:00'
    )
    expect(schedulerLine({ enabled: true, time: '25:99', next_run_at: null })).toBe(
      'Scheduled daily at 25:99 · no valid next run (check QUANT_PAPER_DAILY_TIME)'
    )
    expect(schedulerLine({ enabled: false, time: '16:00', next_run_at: '2026-12-04T16:00:00' })).toBe(
      'Scheduler off — the cycle runs only when started from this panel.'
    )
  })

  it('shows the newer of a run started in the panel and the scheduler last reported', () => {
    const startedHere = { ...cycle, ran_at: '2026-12-03T10:00:00.000001' }
    const scheduled = { ...cycle, ran_at: '2026-12-03T16:00:00.123456' }

    expect(latestCycleResult(startedHere, scheduled)).toBe(scheduled)
    expect(latestCycleResult(scheduled, startedHere)).toBe(scheduled)
    expect(latestCycleResult(startedHere, null)).toBe(startedHere)
    expect(latestCycleResult(null, null)).toBeNull()
  })

  it('states whether a mandate is active, paused, or missing', () => {
    expect(mandateStatusLine(null)).toBe('No mandate — the daily cycle leaves this account untouched.')
    expect(mandateStatusLine(storedMandate)).toBe('Mandate active — weekly rebalance, 2 sleeves.')
    expect(mandateStatusLine({ ...storedMandate, enabled: false })).toBe(
      'Mandate paused — the daily cycle skips this account.'
    )
  })
})
