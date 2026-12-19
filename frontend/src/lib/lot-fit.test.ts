import { describe, expect, it } from 'vitest'
import type { LotFitSummary } from './quant-api'
import {
  cashTargetLines,
  lotFitLines,
  lotFitRun,
  lotsHeldNamesBack,
  minimumHeldNamesBack,
  minimumTradeLines,
  readLotFit,
  type LotFitRun,
} from './lot-fit'

// One readout as the backend's lot_fit_summary writes it: the default monthly run on a
// 300-name index universe, at 1,000,000 of equity and lots of 100 shares.
function summary(overrides: Partial<LotFitSummary> = {}): LotFitSummary {
  return {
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
    ...overrides,
  }
}

const BOARD_LOTS: LotFitRun = { lotSize: 100, initialCash: 1_000_000 }

// What a minimum trade amount of 500 kept out of the same run, as a backend that takes
// the rule writes it: two averages and three fields on the last reading.
const MINIMUM = {
  avg_below_min_names: 4.6,
  avg_below_min_weight: 0.0062,
  last: {
    date: '2026-12-01',
    target_names: 300,
    target_gross: 0.92,
    below_lot_names: 149,
    below_lot_weight: 0.102,
    capital_full_fit: 752_056_714,
    capital_fit_share: 3_404_308,
    min_trade_notional: 500,
    below_min_names: 3,
    below_min_weight: 0.0041,
  },
}

const underMinimum = (overrides: Partial<LotFitSummary> = {}) => summary({ ...MINIMUM, ...overrides })

describe('readLotFit', () => {
  it('is null without a readout', () => {
    for (const absent of [null, undefined, {}, 'lot_fit', 7, [], { rebalances: 24 }]) {
      expect(readLotFit(absent)).toBeNull()
    }
  })

  it('returns the readout when every field is as the backend writes it', () => {
    expect(readLotFit(summary())).toEqual(summary())
  })

  it('leaves out a readout with a field missing or of another kind', () => {
    const base = summary()
    const broken: unknown[] = [
      { ...base, avg_below_lot_names: undefined },
      { ...base, avg_below_lot_weight: '0.156' },
      { ...base, capital_fit_share_max: Number.NaN },
      { ...base, capital_fit_share_max: Number.POSITIVE_INFINITY },
      { ...base, first_target_date: 20250701 },
      { ...base, fit_share: 95 },
      { ...base, fit_share: 1 },
      { ...base, fit_share: 0 },
      { ...base, fit_share: -0.5 },
      { ...base, avg_below_lot_names: -1 },
      { ...base, idle_rebalances: 25 },
      { ...base, last: { date: '2026-12-01' } },
      { ...base, last: { ...base.last, below_lot_names: '149' } },
      { ...base, last: '2026-12-01' },
    ]
    for (const value of broken) expect(readLotFit(value)).toBeNull()
  })

  it('reads what a minimum trade amount kept out where the backend wrote it', () => {
    expect(readLotFit(underMinimum())).toEqual(underMinimum())
  })

  it('leaves out a readout whose minimum trade amount is written only in part', () => {
    const base = summary()
    const full = underMinimum()
    const broken: unknown[] = [
      { ...base, avg_below_min_names: 4.6 },
      { ...base, avg_below_min_names: 4.6, avg_below_min_weight: 0.0062 },
      { ...full, avg_below_min_names: -1 },
      { ...full, avg_below_min_weight: '0.0062' },
      { ...full, last: { ...base.last, min_trade_notional: 500 } },
      { ...full, last: { ...full.last, below_min_names: '3' } },
      { ...full, last: { ...full.last, below_min_weight: Number.NaN } },
      // The last reading's three without the two averages.
      { ...base, last: full.last },
    ]
    for (const value of broken) expect(readLotFit(value)).toBeNull()
  })

  it('reads a run that never had a target', () => {
    const idle = {
      rebalances: 3,
      idle_rebalances: 3,
      fit_share: 0.95,
      first_target_date: null,
      avg_target_names: 0,
      avg_below_lot_names: 0,
      avg_below_lot_weight: 0,
      capital_fit_share_max: 0,
      last: null,
    }
    expect(readLotFit(idle)).toEqual(idle)
  })
})

describe('lotFitRun', () => {
  it('reads the lot size and the starting capital the run recorded', () => {
    expect(lotFitRun({ config: { initial_cash: 1_000_000, lot_size: 100 } })).toEqual(BOARD_LOTS)
  })

  it('reads each on its own, and leaves out the one it cannot read', () => {
    expect(lotFitRun({ config: { initial_cash: 250_000 } })).toEqual({
      lotSize: null,
      initialCash: 250_000,
    })
    expect(lotFitRun({ config: { lot_size: 1 } })).toEqual({ lotSize: 1, initialCash: null })
  })

  it('reads no starting capital from zero', () => {
    expect(lotFitRun({ config: { initial_cash: 0, lot_size: 100 } })).toEqual({
      lotSize: 100,
      initialCash: null,
    })
  })

  it('reads nothing from a manifest without them or with another kind', () => {
    const none = { lotSize: null, initialCash: null }
    for (const absent of [null, undefined, {}, { config: 'cn' }, { config: null }]) {
      expect(lotFitRun(absent)).toEqual(none)
    }
    expect(lotFitRun({ config: { initial_cash: '1e6', lot_size: 0 } })).toEqual(none)
    expect(lotFitRun({ config: { initial_cash: -5, lot_size: 100.5 } })).toEqual(none)
  })
})

describe('lotsHeldNamesBack', () => {
  it('is true from one target name per rebalance on average', () => {
    expect(lotsHeldNamesBack(summary({ avg_below_lot_names: 1 }))).toBe(true)
    expect(lotsHeldNamesBack(summary({ avg_below_lot_names: 188.1 }))).toBe(true)
    expect(lotsHeldNamesBack(summary({ avg_below_lot_names: 0.99 }))).toBe(false)
    expect(lotsHeldNamesBack(summary({ avg_below_lot_names: 0 }))).toBe(false)
  })
})

describe('minimumHeldNamesBack', () => {
  it('is true from one target name per rebalance on average', () => {
    expect(minimumHeldNamesBack(underMinimum({ avg_below_min_names: 1 }))).toBe(true)
    expect(minimumHeldNamesBack(underMinimum())).toBe(true)
    expect(minimumHeldNamesBack(underMinimum({ avg_below_min_names: 0.99 }))).toBe(false)
  })

  it('is false where the readout does not state a minimum trade amount', () => {
    expect(minimumHeldNamesBack(summary())).toBe(false)
  })
})

describe('minimumTradeLines', () => {
  it('states what the minimum trade amount kept out, and the weight that left in cash', () => {
    expect(minimumTradeLines(underMinimum())).toEqual([
      '最小交易金额 500 · 299 个目标股票里 4 个低于它',
      '它们的目标权重占资金 0.62%(18 次有目标的调仓平均),在该股票未持有时留在现金里:低于最小交易金额的仓位不开仓。',
    ])
  })

  it('counts every rebalance in the average when each had a target', () => {
    const lines = minimumTradeLines(underMinimum({ rebalances: 18, idle_rebalances: 0 }))
    expect(lines[1]).toContain('18 次调仓平均),在该股票未持有时留在现金里')
  })

  it('names one target name in the singular', () => {
    expect(minimumTradeLines(underMinimum({ avg_target_names: 1.2, avg_below_min_names: 1 }))[0]).toBe(
      '最小交易金额 500 · 1 个目标股票里 1 个低于它'
    )
  })

  it('is empty while the minimum trade amount held less than one target name out per rebalance', () => {
    const few = underMinimum({ avg_below_min_names: 0.99, avg_below_min_weight: 0.0001 })
    expect(minimumTradeLines(few)).toEqual([])
  })

  it('is empty where the readout does not state the minimum trade amount', () => {
    expect(minimumTradeLines(summary())).toEqual([])
    // The averages without the amount on the last reading: nothing to name the rule by.
    expect(minimumTradeLines({ ...underMinimum(), last: summary().last })).toEqual([])
  })
})

describe('lotFitLines', () => {
  it('states what the lots kept out, and the equity at which they would have kept little', () => {
    expect(lotFitLines(summary(), BOARD_LOTS)).toEqual([
      '整手取舍 · 每手 100 股 · 299 个目标股票里 188 个不足一手',
      '它们的目标权重占资金 15.60%(18 次有目标的调仓平均),留在了现金里:不足一手的目标不买入。',
      '资金大约 14,072,915 时,整手取舍只会让不到 5% 的目标权重落空(每次调仓都是如此;这次运行从 1,000,000 起步)。',
    ])
  })

  it('counts every rebalance in the average when each had a target', () => {
    const lines = lotFitLines(summary({ rebalances: 18, idle_rebalances: 0 }), BOARD_LOTS)
    expect(lines[1]).toContain('18 次调仓平均),留在了现金里')
  })

  it('leaves out the lot size the run did not record', () => {
    const lines = lotFitLines(summary(), { lotSize: null, initialCash: 1_000_000 })
    expect(lines[0]).toBe('整手取舍 · 299 个目标股票里 188 个不足一手')
  })

  it('names one share in the singular', () => {
    const lines = lotFitLines(summary(), { lotSize: 1, initialCash: 1_000_000 })
    expect(lines[0]).toBe('整手取舍 · 每手 1 股 · 299 个目标股票里 188 个不足一手')
  })

  it('states the capital only while more of it would have changed the book', () => {
    const few = summary({ avg_below_lot_names: 3.2, avg_below_lot_weight: 0.002, capital_fit_share_max: 228_000 })
    expect(lotFitLines(few, { lotSize: 100, initialCash: 100_000_000 })).toHaveLength(2)
    expect(lotFitLines(few, { lotSize: 100, initialCash: 228_000 })).toHaveLength(2)
  })

  it('states the capital without a starting one to compare it with', () => {
    const lines = lotFitLines(summary(), { lotSize: 100, initialCash: null })
    expect(lines).toHaveLength(3)
    expect(lines[2]).toBe(
      '资金大约 14,072,915 时,整手取舍只会让不到 5% 的目标权重落空(每次调仓都是如此)。'
    )
  })

  it('floors the two counts so they keep their order', () => {
    const lines = lotFitLines(
      summary({ avg_target_names: 10.4, avg_below_lot_names: 9.6 }),
      BOARD_LOTS
    )
    expect(lines[0]).toBe('整手取舍 · 每手 100 股 · 10 个目标股票里 9 个不足一手')
  })

  it('takes the share from the readout', () => {
    const lines = lotFitLines(summary({ fit_share: 0.9 }), BOARD_LOTS)
    expect(lines[2]).toContain('不到 10% 的目标权重落空')
  })

  it('states both equities as whole numbers, the form the capital field takes', () => {
    const cents = summary({ capital_fit_share_max: 14_072_915.37 })
    expect(lotFitLines(cents, { lotSize: 100, initialCash: 999_999.6 })[2]).toBe(
      '资金大约 14,072,915 时,整手取舍只会让不到 5% 的目标权重落空(每次调仓都是如此;这次运行从 1,000,000 起步)。'
    )
  })
})

describe('cashTargetLines', () => {
  it('states how many rebalances had an all-cash target, and when the first one did not', () => {
    expect(cashTargetLines(summary())).toEqual([
      '目标全为现金的调仓 · 6 / 24 次',
      '这几次调仓没有股票带目标权重,所以什么都没买。第一次带持仓目标的调仓在 2025-07-01 执行。',
    ])
  })

  it('is empty when every rebalance had a target', () => {
    expect(cashTargetLines(summary({ idle_rebalances: 0 }))).toEqual([])
  })

  it('states a run that never had a target', () => {
    expect(
      cashTargetLines(
        summary({
          idle_rebalances: 24,
          first_target_date: null,
          avg_target_names: 0,
          avg_below_lot_names: 0,
          avg_below_lot_weight: 0,
          capital_fit_share_max: 0,
          last: null,
        })
      )
    ).toEqual([
      '目标全为现金的调仓 · 24 / 24 次',
      '没有哪次调仓有股票带目标权重,所以什么都没买。',
    ])
  })

  it('says the rebalances were every sleeve warming up when the readout states it', () => {
    expect(cashTargetLines(summary({ warmup_rebalances: 6 }))).toEqual([
      '目标全为现金的调仓 · 6 / 24 次',
      '这几次调仓没有股票带目标权重,所以什么都没买。每次都是所有策略还在预热:策略要等历史长度够用才会给出目标。第一次带持仓目标的调仓在 2025-07-01 执行。',
    ])
  })

  it('counts the warm-up rebalances when some all-cash rebalances had another cause', () => {
    expect(cashTargetLines(summary({ warmup_rebalances: 4 }))[1]).toBe(
      '这几次调仓没有股票带目标权重,所以什么都没买。其中 4 次是所有策略还在预热:策略要等历史长度够用才会给出目标。第一次带持仓目标的调仓在 2025-07-01 执行。'
    )
    expect(cashTargetLines(summary({ warmup_rebalances: 1 }))[1]).toContain('其中 1 次是所有策略还在预热')
  })

  it('reads the warm-up count, which may run one ahead of the executed count', () => {
    expect(readLotFit({ ...summary(), warmup_rebalances: 7 })?.warmup_rebalances).toBe(7)
    // A result that states none keeps the wording it had
    expect(readLotFit(summary())).not.toHaveProperty('warmup_rebalances')
  })

  it('leaves out a readout whose warm-up count is not a count within reach of the idle one', () => {
    expect(readLotFit({ ...summary(), warmup_rebalances: 8 })).toBeNull()
    expect(readLotFit({ ...summary(), warmup_rebalances: 1.5 })).toBeNull()
    expect(readLotFit({ ...summary(), warmup_rebalances: -1 })).toBeNull()
  })

  it('uses the singular for a run of one rebalance', () => {
    expect(cashTargetLines(summary({ rebalances: 1, idle_rebalances: 1 }))[0]).toBe(
      '目标全为现金的调仓 · 1 / 1 次'
    )
  })
})
