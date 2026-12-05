import { describe, expect, it } from 'vitest'
import {
  paperLotFitLine,
  paperLotFitLines,
  paperLotsHeldNamesBack,
  paperMinimumHeldNamesBack,
  paperMinimumTradeLine,
  paperMinimumTradeLines,
  readPaperLotFit,
  type PaperLotFit,
} from './lot-fit'

// One reading as the backend writes it for a paper rebalance: a 300-name target at
// 1,000,000 of equity and lots of 100 shares (RebalanceExecutionReport.lot_fit_reading).
function reading(overrides: Partial<PaperLotFit> = {}): PaperLotFit {
  return {
    fit_share: 0.95,
    lot_size: 100,
    equity: 1_000_000,
    target_names: 300,
    target_gross: 0.8619,
    below_lot_names: 196,
    below_lot_weight: 0.1676,
    capital_full_fit: 718_488_372.09,
    capital_fit_share: 4_051_014.81,
    ...overrides,
  }
}

// Nothing below one lot: the reading of a rebalance lots left alone.
const NOTHING_HELD_BACK = { below_lot_names: 0, below_lot_weight: 0 }

// What a minimum trade amount of 500 kept out of the same book, as a backend that takes
// the rule writes it.
const MINIMUM = { min_trade_notional: 500, below_min_names: 5, below_min_weight: 0.005 }

// Nothing below the minimum trade amount.
const NOTHING_BELOW_MINIMUM = { below_min_names: 0, below_min_weight: 0 }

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

describe('readPaperLotFit', () => {
  it('is null without a reading', () => {
    for (const absent of [null, undefined, {}, 'lot_fit', 7, [], { target_names: 300 }]) {
      expect(readPaperLotFit(absent)).toBeNull()
    }
  })

  it('returns the reading when every field is as the backend writes it', () => {
    expect(readPaperLotFit(reading())).toEqual(reading())
  })

  it('leaves out a reading with a field missing or of another kind', () => {
    const base = reading()
    const broken: unknown[] = [
      { ...base, below_lot_names: undefined },
      { ...base, below_lot_weight: '0.1676' },
      { ...base, capital_full_fit: Number.NaN },
      { ...base, capital_full_fit: Number.POSITIVE_INFINITY },
      { ...base, capital_fit_share: -1 },
      { ...base, fit_share: 95 },
      { ...base, fit_share: 1 },
      { ...base, fit_share: 0 },
      { ...base, lot_size: 0 },
      { ...base, lot_size: -100 },
      { ...base, lot_size: 100.5 },
      { ...base, lot_size: '100' },
      { ...base, lot_size: undefined },
      { ...base, equity: 0 },
      { ...base, equity: -5 },
      { ...base, equity: '1000000' },
      { ...base, equity: undefined },
      { ...base, below_lot_names: 301 },
    ]
    for (const value of broken) expect(readPaperLotFit(value)).toBeNull()
  })

  it('reads a target of cash alone, and a lot of one share', () => {
    expect(readPaperLotFit(CASH_ALONE)).toEqual(CASH_ALONE)
    expect(readPaperLotFit(reading({ lot_size: 1 }))).toEqual(reading({ lot_size: 1 }))
  })

  it('reads what a minimum trade amount kept out where the backend wrote it', () => {
    const withMinimum = reading(MINIMUM)
    expect(readPaperLotFit(withMinimum)).toEqual(withMinimum)
  })

  it('leaves out a reading whose minimum trade amount is written only in part', () => {
    const base = reading()
    const broken: unknown[] = [
      { ...base, min_trade_notional: 500 },
      { ...base, min_trade_notional: 500, below_min_names: 5 },
      { ...base, below_min_names: 5 },
      { ...base, ...MINIMUM, min_trade_notional: '500' },
      { ...base, ...MINIMUM, below_min_weight: -1 },
    ]
    for (const value of broken) expect(readPaperLotFit(value)).toBeNull()
  })
})

describe('paperLotsHeldNamesBack', () => {
  it('is true from one target name', () => {
    expect(paperLotsHeldNamesBack(reading({ below_lot_names: 1 }))).toBe(true)
    expect(paperLotsHeldNamesBack(reading())).toBe(true)
    expect(paperLotsHeldNamesBack(reading(NOTHING_HELD_BACK))).toBe(false)
  })
})

describe('paperLotFitLines', () => {
  it('states what the lots kept out, and the equity at which they would have kept little', () => {
    expect(paperLotFitLines(reading())).toEqual([
      'Lot Fit · lots of 100 shares · 196 of 300 target names below one lot',
      'Their target weight, 16.76% of equity, stayed in cash: a target worth less than one lot buys no shares.',
      'With about 4,051,015 of equity, lots would have kept under 5% of the target weight out; this rebalance was planned at 1,000,000.',
    ])
  })

  it('is empty while lots kept no target name out, and without a reading it can read', () => {
    expect(paperLotFitLines(reading(NOTHING_HELD_BACK))).toEqual([])
    for (const absent of [null, undefined, {}, { ...reading(), equity: 0 }]) {
      expect(paperLotFitLines(readPaperLotFit(absent))).toEqual([])
    }
  })

  it('states the capital only while more of it would have changed the book', () => {
    const few = reading({ below_lot_names: 19, below_lot_weight: 0.0029 })
    expect(paperLotFitLines({ ...few, capital_fit_share: 228_000, equity: 100_000_000 })).toHaveLength(2)
    // At the equity it was planned at, the capital is nothing to reach for.
    expect(paperLotFitLines({ ...few, capital_fit_share: 1_000_000, equity: 1_000_000 })).toHaveLength(2)
  })

  it('takes the share from the reading', () => {
    expect(paperLotFitLines(reading({ fit_share: 0.9 }))[2]).toContain(
      'kept under 10% of the target weight out'
    )
  })

  it('states both equities as whole numbers, the form the capital field takes', () => {
    const cents = reading({ capital_fit_share: 4_051_014.81, equity: 999_999.6 })
    expect(paperLotFitLines(cents)[2]).toBe(
      'With about 4,051,015 of equity, lots would have kept under 5% of the target weight out; this rebalance was planned at 1,000,000.'
    )
  })

  it('names one share in the singular', () => {
    expect(paperLotFitLines(reading({ lot_size: 1 }))[0]).toBe(
      'Lot Fit · lots of 1 share · 196 of 300 target names below one lot'
    )
  })

  it('names one target name in the singular', () => {
    expect(paperLotFitLines(reading({ target_names: 1, below_lot_names: 1 }))[0]).toBe(
      'Lot Fit · lots of 100 shares · 1 of 1 target name below one lot'
    )
  })

  it('states a target of cash alone', () => {
    expect(paperLotFitLines(CASH_ALONE)).toEqual([
      'All-cash Target',
      'No name carried a target weight, so nothing was bought.',
    ])
  })
})

describe('paperMinimumHeldNamesBack', () => {
  it('is true from one target name the minimum trade amount kept out', () => {
    expect(paperMinimumHeldNamesBack(reading({ ...MINIMUM, below_min_names: 1 }))).toBe(true)
    expect(paperMinimumHeldNamesBack(reading(MINIMUM))).toBe(true)
    expect(paperMinimumHeldNamesBack(reading({ ...MINIMUM, ...NOTHING_BELOW_MINIMUM }))).toBe(false)
  })

  it('is false where the reading does not state a minimum trade amount', () => {
    expect(paperMinimumHeldNamesBack(reading())).toBe(false)
  })
})

describe('paperMinimumTradeLines', () => {
  it('states what the minimum trade amount kept out of the book, and the weight that left in cash', () => {
    expect(paperMinimumTradeLines(reading(MINIMUM))).toEqual([
      'Minimum Trade Amount 500 · 5 of 300 target names below it',
      'Their target weight, 0.50% of equity, stays in cash where the name is not held: a position worth less than the minimum trade amount is not opened.',
    ])
  })

  it('is stated on its own where lots kept nothing out of the book', () => {
    const alone = reading({ ...NOTHING_HELD_BACK, ...MINIMUM })
    expect(paperLotFitLines(alone)).toEqual([])
    expect(paperMinimumTradeLines(alone)).toHaveLength(2)
  })

  it('names one target name in the singular', () => {
    expect(paperMinimumTradeLines(reading({ ...MINIMUM, target_names: 1, below_min_names: 1 }))[0]).toBe(
      'Minimum Trade Amount 500 · 1 of 1 target name below it'
    )
  })

  it('is empty while the minimum trade amount kept no target name out, and without a reading it can read', () => {
    expect(paperMinimumTradeLines(reading({ ...MINIMUM, ...NOTHING_BELOW_MINIMUM }))).toEqual([])
    for (const absent of [null, undefined, {}, { ...reading(), equity: 0 }]) {
      expect(paperMinimumTradeLines(readPaperLotFit(absent))).toEqual([])
    }
  })

  it('is empty for a target of cash alone', () => {
    expect(paperMinimumTradeLines({ ...CASH_ALONE, ...MINIMUM, ...NOTHING_BELOW_MINIMUM })).toEqual([])
  })
})

describe('paperMinimumTradeLine', () => {
  it('states in one line what the minimum trade amount kept out of the book', () => {
    expect(paperMinimumTradeLine(reading(MINIMUM))).toBe(
      'The minimum trade amount of 500 kept 5 of 300 target names out of the book where they were not held; 0.50% of equity stayed in cash.'
    )
  })

  it('names one target name in the singular', () => {
    expect(paperMinimumTradeLine(reading({ ...MINIMUM, target_names: 1, below_min_names: 1 }))).toBe(
      'The minimum trade amount of 500 kept 1 of 1 target name out of the book where they were not held; 0.50% of equity stayed in cash.'
    )
  })

  it("is '' while the minimum trade amount kept no target name out, and without a reading it can read", () => {
    expect(paperMinimumTradeLine(reading({ ...MINIMUM, ...NOTHING_BELOW_MINIMUM }))).toBe('')
    for (const absent of [null, undefined, {}, { ...reading(), lot_size: 0 }]) {
      expect(paperMinimumTradeLine(readPaperLotFit(absent))).toBe('')
    }
  })

  it("is '' for a target of cash alone", () => {
    expect(paperMinimumTradeLine(CASH_ALONE)).toBe('')
  })
})

describe('paperLotFitLine', () => {
  it('states in one line what the lots kept out of the book', () => {
    expect(paperLotFitLine(reading())).toBe(
      'Lots kept 196 of 300 target names out of the book; 16.76% of equity stayed in cash.'
    )
  })

  it('names one target name in the singular', () => {
    expect(paperLotFitLine(reading({ target_names: 1, below_lot_names: 1 }))).toBe(
      'Lots kept 1 of 1 target name out of the book; 16.76% of equity stayed in cash.'
    )
  })

  it("is '' while lots kept no target name out, and without a reading it can read", () => {
    expect(paperLotFitLine(reading(NOTHING_HELD_BACK))).toBe('')
    for (const absent of [null, undefined, {}, { ...reading(), lot_size: 0 }]) {
      expect(paperLotFitLine(readPaperLotFit(absent))).toBe('')
    }
  })

  it('states a target of cash alone', () => {
    expect(paperLotFitLine(CASH_ALONE)).toBe(
      'No name carried a target weight at this rebalance, so nothing was bought.'
    )
  })
})
