import { describe, expect, it } from 'vitest'
import {
  capitalFitLines,
  paperCapitalFitLine,
  paperCapitalFitLines,
  readCapitalFit,
  readPaperCapitalFit,
  type CapitalFitLast,
  type CapitalFitSummary,
  type PaperCapitalFit,
} from './capital-fit'

// One reading as the backend writes it for a paper rebalance: a 300-name target at
// 100,000 of equity and lots of 100 shares (RebalanceExecutionReport.capital_fit_reading).
function reading(overrides: Partial<PaperCapitalFit> = {}): PaperCapitalFit {
  return {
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
    ...overrides,
  }
}

// The fit kept no name: every one of them needed more equity than the cap allows.
const NOTHING_KEPT: PaperCapitalFit = {
  ...reading(),
  kept_names: 0,
  kept_weight: 0,
  gross: 0,
  scale: 0,
}

// A target of cash alone: the fit had no name to fit.
const CASH_ALONE: PaperCapitalFit = {
  ...reading(),
  target_names: 0,
  kept_names: 0,
  target_gross: 0,
  kept_weight: 0,
  gross: 0,
  scale: 0,
}

// The last row of a run: a reading with the date of the rebalance it was taken at.
const LAST: CapitalFitLast = {
  date: '2026-12-01',
  target_names: 300,
  kept_names: 111,
  target_gross: 0.861865,
  kept_weight: 0.724288,
  gross: 0.861865,
  scale: 1.189948,
  capped_names: 0,
  max_weight: 0.25,
}

// A backtest's readout as the backend writes it: a 300-name index universe at
// 1,000,000, 24 rebalances of which 18 had a target, lots of 100 shares.
const SUMMARY: CapitalFitSummary = {
  rebalances: 24,
  idle_rebalances: 6,
  max_weight: 0.25,
  first_target_date: '2025-01-02',
  avg_target_names: 299.1111,
  avg_kept_names: 99.0,
  avg_kept_share: 0.743227,
  avg_scale: 1.352029,
  avg_gross: 0.575874,
  capped_names_total: 0,
  last: LAST,
}

const RUN = { lotSize: 100, initialCash: 1_000_000 }

// The same readout on the wire, under the switch that says the rule ran.
const ON_THE_WIRE = { applied: true, ...SUMMARY }

describe('readCapitalFit', () => {
  it('is null without a readout', () => {
    for (const absent of [null, undefined, {}, 'capital_fit', 7, [], { applied: true }]) {
      expect(readCapitalFit(absent)).toBeNull()
    }
  })

  it('is null for a run that did not use the fit', () => {
    // The backend writes the switch and nothing else.
    expect(readCapitalFit({ applied: false })).toBeNull()
    expect(readCapitalFit({ applied: false, ...SUMMARY })).toBeNull()
  })

  it('returns the readout when every field is as the backend writes it', () => {
    expect(readCapitalFit(ON_THE_WIRE)).toEqual(SUMMARY)
  })

  it('leaves out a readout with a field missing or of another kind', () => {
    const broken: unknown[] = [
      // The readout as the backend writes it, so only the field named differs.
      { ...ON_THE_WIRE, applied: 'true' },
      { ...ON_THE_WIRE, rebalances: undefined },
      { ...ON_THE_WIRE, idle_rebalances: 6.5 },
      { ...ON_THE_WIRE, max_weight: 0 },
      { ...ON_THE_WIRE, max_weight: 1.01 },
      { ...ON_THE_WIRE, max_weight: '0.25' },
      { ...ON_THE_WIRE, avg_target_names: undefined },
      { ...ON_THE_WIRE, avg_kept_names: -1 },
      { ...ON_THE_WIRE, avg_kept_share: Number.NaN },
      { ...ON_THE_WIRE, avg_scale: Number.POSITIVE_INFINITY },
      { ...ON_THE_WIRE, avg_gross: '0.575874' },
      { ...ON_THE_WIRE, capped_names_total: 1.5 },
      { ...ON_THE_WIRE, first_target_date: 20250102 },
      { ...ON_THE_WIRE, last: undefined },
      { ...ON_THE_WIRE, last: { ...LAST, date: undefined } },
      { ...ON_THE_WIRE, last: { ...LAST, kept_names: undefined } },
      { ...ON_THE_WIRE, last: { ...LAST, target_gross: '0.861865' } },
      { ...ON_THE_WIRE, last: { ...LAST, scale: -1.84 } },
      { ...ON_THE_WIRE, last: 'none' },
      { ...ON_THE_WIRE, last: { ...LAST, kept_names: 301 } },
    ]
    for (const value of broken) expect(readCapitalFit(value)).toBeNull()
  })

  it('leaves out a readout whose counts disagree', () => {
    const idle = SUMMARY.rebalances + 1
    const broken: unknown[] = [
      { ...ON_THE_WIRE, idle_rebalances: idle },
      // More names kept than the target held.
      { ...ON_THE_WIRE, avg_kept_names: SUMMARY.avg_target_names + 1 },
      // Rebalances that had a target, and no last row to read for them.
      { ...ON_THE_WIRE, last: null },
      { ...ON_THE_WIRE, first_target_date: null },
      // No rebalance with a target, and a last row all the same.
      { ...ON_THE_WIRE, idle_rebalances: SUMMARY.rebalances },
      { ...ON_THE_WIRE, idle_rebalances: SUMMARY.rebalances, last: null, avg_kept_names: 3 },
    ]
    for (const value of broken) expect(readCapitalFit(value)).toBeNull()
  })

  it('reads a run whose every rebalance had a target of cash alone', () => {
    const idle: CapitalFitSummary = {
      rebalances: 3,
      idle_rebalances: 3,
      max_weight: 0.25,
      first_target_date: null,
      avg_target_names: 0,
      avg_kept_names: 0,
      avg_kept_share: 0,
      avg_scale: 0,
      avg_gross: 0,
      capped_names_total: 0,
      last: null,
    }

    expect(readCapitalFit({ applied: true, ...idle })).toEqual(idle)
  })
})

describe('readPaperCapitalFit', () => {
  it('is null without a reading', () => {
    for (const absent of [null, undefined, {}, 'capital_fit', 7, [], { target_names: 300 }]) {
      expect(readPaperCapitalFit(absent)).toBeNull()
    }
  })

  it('returns the reading when every field is as the backend writes it', () => {
    expect(readPaperCapitalFit(reading())).toEqual(reading())
  })

  it('leaves out a reading with a field missing or of another kind', () => {
    const base = reading()
    const broken: unknown[] = [
      { ...base, target_names: undefined },
      { ...base, kept_names: '23' },
      { ...base, target_gross: Number.NaN },
      { ...base, kept_weight: Number.POSITIVE_INFINITY },
      { ...base, gross: -0.86 },
      { ...base, scale: '1.84' },
      { ...base, capped_names: 0.5 },
      { ...base, max_weight: 0 },
      { ...base, max_weight: 1.01 },
      { ...base, max_weight: undefined },
      { ...base, lot_size: 0 },
      { ...base, lot_size: 100.5 },
      { ...base, lot_size: '100' },
      { ...base, equity: 0 },
      { ...base, equity: -5 },
      { ...base, equity: undefined },
    ]
    for (const value of broken) expect(readPaperCapitalFit(value)).toBeNull()
  })

  it('leaves out a reading whose counts disagree', () => {
    const base = reading()
    const broken: unknown[] = [
      // More names kept than the target held.
      { ...base, kept_names: 301 },
      // Target names, and no weight they carry.
      { ...base, target_gross: 0 },
      // Names kept, and no weight, gross or scale to hold them with.
      { ...base, kept_weight: 0 },
      { ...base, gross: 0 },
      { ...base, scale: 0 },
      // No name kept, and a weight, a gross or a scale all the same.
      { ...base, kept_names: 0 },
      { ...NOTHING_KEPT, kept_weight: 0.1 },
      { ...NOTHING_KEPT, scale: 1.5 },
    ]
    for (const value of broken) expect(readPaperCapitalFit(value)).toBeNull()
  })

  it('reads a reading that kept no name, a target of cash alone, and a lot of one share', () => {
    expect(readPaperCapitalFit(NOTHING_KEPT)).toEqual(NOTHING_KEPT)
    expect(readPaperCapitalFit(CASH_ALONE)).toEqual(CASH_ALONE)
    expect(readPaperCapitalFit(reading({ lot_size: 1 }))).toEqual(reading({ lot_size: 1 }))
  })
})

describe('capitalFitLines', () => {
  it('states how many names were kept, what they carried, and the cap on a kept name', () => {
    expect(capitalFitLines(SUMMARY, RUN)).toEqual([
      'Capital Fit · lots of 100 shares · 99 of 299 target names kept on average',
      "The kept names carried 74.32% of the target's weight on average and were scaled up by 1.35, to 57.59% of equity.",
      'No kept name was cut to the cap of 25.00% of equity.',
    ])
  })

  it('states the cap where it cut names down to it', () => {
    const capped: CapitalFitSummary = {
      ...SUMMARY,
      max_weight: 0.1,
      capped_names_total: 6,
      last: { ...LAST, max_weight: 0.1, capped_names: 2 },
    }

    expect(capitalFitLines(capped, RUN).slice(2)).toEqual([
      'The cap of 10.00% of equity cut 6 kept names down to it over the run; a name counts once a rebalance.',
    ])
    expect(capitalFitLines({ ...capped, capped_names_total: 1 }, RUN).slice(2)).toEqual([
      'The cap of 10.00% of equity cut 1 kept name down to it over the run; a name counts once a rebalance.',
    ])
  })

  it('states a run that kept no name', () => {
    const none: CapitalFitSummary = {
      ...SUMMARY,
      avg_kept_names: 0,
      avg_kept_share: 0,
      avg_scale: 0,
      avg_gross: 0,
      last: { ...LAST, kept_names: 0, kept_weight: 0, gross: 0, scale: 0 },
    }

    expect(capitalFitLines(none, RUN)).toEqual([
      'Capital Fit · lots of 100 shares · 0 of 299 target names kept on average',
      'No target name could be held in lots at this equity on average, so every fitted book was cash alone.',
    ])
  })

  it('leaves out the lot size a manifest does not carry', () => {
    expect(capitalFitLines(SUMMARY, { lotSize: null, initialCash: null })[0]).toBe(
      'Capital Fit · 99 of 299 target names kept on average'
    )
  })

  it('is empty for a run whose every rebalance had a target of cash alone', () => {
    const idle: CapitalFitSummary = { ...SUMMARY, rebalances: 6, idle_rebalances: 6, last: null, first_target_date: null }

    expect(capitalFitLines(idle, RUN)).toEqual([])
  })
})

describe('paperCapitalFitLines', () => {
  it('states what the fit kept of the target, at what lot size', () => {
    expect(paperCapitalFitLines(reading())).toEqual([
      'Capital Fit · lots of 100 shares · 23 of 300 target names kept',
      "The kept names carried 54.33% of the target's weight and were scaled up by 1.84, to 86.19% of equity.",
      'No kept name was cut to the cap of 25.00% of equity.',
    ])
  })

  it('states a rebalance that kept no name', () => {
    expect(paperCapitalFitLines(NOTHING_KEPT)).toEqual([
      'Capital Fit · lots of 100 shares · 0 of 300 target names kept',
      'No target name could be held in lots at this equity, so the fitted book is cash alone.',
    ])
  })

  it('states the cap where it cut names down to it', () => {
    const capped = reading({ max_weight: 0.06, capped_names: 2 })

    expect(paperCapitalFitLines(capped).slice(2)).toEqual([
      'The cap of 6.00% of equity cut 2 kept names down to it.',
    ])
    expect(paperCapitalFitLines({ ...capped, capped_names: 1 }).slice(2)).toEqual([
      'The cap of 6.00% of equity cut 1 kept name down to it.',
    ])
  })

  it('states a lot of one share, and every name kept', () => {
    const all = reading({ lot_size: 1, kept_names: 300, kept_weight: 0.861865, scale: 1.0 })

    expect(paperCapitalFitLines(all)[0]).toBe('Capital Fit · lots of 1 share · 300 of 300 target names kept')
  })

  it('is empty without a reading, and for a target of cash alone', () => {
    expect(paperCapitalFitLines(null)).toEqual([])
    expect(paperCapitalFitLines(CASH_ALONE)).toEqual([])
  })
})

describe('paperCapitalFitLine', () => {
  it('states in one line what the fit kept of the target', () => {
    expect(paperCapitalFitLine(reading())).toBe(
      "The capital fit kept 23 of 300 target names and scaled them up by 1.84 to 86.19% of equity; the kept names carried 54.33% of the target's weight."
    )
  })

  it('states a rebalance that kept no name', () => {
    expect(paperCapitalFitLine(NOTHING_KEPT)).toBe(
      'The capital fit kept none of the 300 target names: none could be held in lots at this equity, so the fitted book was cash alone.'
    )
  })

  it('is empty without a reading, and for a target of cash alone', () => {
    expect(paperCapitalFitLine(null)).toBe('')
    expect(paperCapitalFitLine(CASH_ALONE)).toBe('')
  })
})
