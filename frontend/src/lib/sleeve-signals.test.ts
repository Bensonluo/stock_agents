import { describe, expect, it } from 'vitest'
import { readSleevesWithoutSignal, sleeveSignalLines } from './sleeve-signals'

// One sleeve of the attribution table as the backend writes it after a run in which the
// strategy named no target at its first rebalances.
const WARMING = {
  avg_weight: 0.2,
  annualized_return: 0.0,
  annualized_volatility: 0.0,
  sharpe: null,
  cumulative_return_contribution: 0.0,
  rebalances_without_signal: 11,
  first_signal_date: '2024-12-31',
  inactive_reasons: { insufficient_history: 11 },
}

describe('readSleevesWithoutSignal', () => {
  it('reads the sleeves that named no target, the one that sat out most first', () => {
    const read = readSleevesWithoutSignal({
      defensive: { ...WARMING, rebalances_without_signal: 5, inactive_reasons: { insufficient_history: 5 } },
      dual_momentum: WARMING,
    })
    expect(read?.map((s) => s.name)).toEqual(['dual_momentum', 'defensive'])
    expect(read?.[0]).toEqual({
      name: 'dual_momentum',
      rebalances: 11,
      firstDate: '2024-12-31',
      reasons: { insufficient_history: 11 },
    })
  })

  it('reads a sleeve that never named a target', () => {
    const read = readSleevesWithoutSignal({ a: { ...WARMING, first_signal_date: null } })
    expect(read?.[0].firstDate).toBeNull()
  })

  it('reads nothing from sleeves that always named a target or from no table at all', () => {
    const active = { avg_weight: 1, annualized_return: 0.1, annualized_volatility: 0.1, sharpe: 1, cumulative_return_contribution: 0.1 }
    expect(readSleevesWithoutSignal({ a: active })).toBeNull()
    expect(readSleevesWithoutSignal(undefined)).toBeNull()
    expect(readSleevesWithoutSignal({})).toBeNull()
  })

  it('leaves out a sleeve whose statement is not whole', () => {
    const { first_signal_date: _dropped, ...partial } = WARMING
    expect(readSleevesWithoutSignal({ a: partial })).toBeNull()
    expect(readSleevesWithoutSignal({ a: { ...WARMING, rebalances_without_signal: 0 } })).toBeNull()
    expect(readSleevesWithoutSignal({ a: { ...WARMING, rebalances_without_signal: -2 } })).toBeNull()
    expect(readSleevesWithoutSignal({ a: { ...WARMING, inactive_reasons: {} } })).toBeNull()
    expect(readSleevesWithoutSignal({ a: { ...WARMING, first_signal_date: 20241231 } })).toBeNull()
  })
})

describe('sleeveSignalLines', () => {
  it('states how often and why a sleeve named no target, and when it first did', () => {
    expect(
      sleeveSignalLines([
        {
          name: 'dual_momentum',
          rebalances: 11,
          firstDate: '2024-12-31',
          reasons: { insufficient_history: 11 },
        },
      ])
    ).toEqual([
      'Sleeves Without a Target · 1 sleeve',
      'dual_momentum named no target at 11 rebalances, short of the history its strategy needs at each of them; its first target came on 2024-12-31.',
      'A sleeve without a target carries no weight, so its return and correlation cover the rest of the run.',
    ])
  })

  it('keeps the reasons apart and states a sleeve that never named one', () => {
    expect(
      sleeveSignalLines([
        {
          name: 'mean_reversion',
          rebalances: 11,
          firstDate: null,
          reasons: { insufficient_history: 5, no_oversold_uptrend_pullbacks: 6 },
        },
      ])[1]
    ).toBe(
      'mean_reversion named no target at 11 rebalances, short of the history its strategy needs at 5 of them and for other reasons at 6 of them (no_oversold_uptrend_pullbacks); it named none in this run.'
    )
  })

  it('uses the singular and lists the other reasons, at most four', () => {
    const line = sleeveSignalLines([
      {
        name: 'defensive',
        rebalances: 5,
        firstDate: '2024-06-28',
        reasons: { r_one: 1, r_two: 1, r_three: 1, r_four: 1, r_five: 1 },
      },
    ])
    expect(line[0]).toBe('Sleeves Without a Target · 1 sleeve')
    expect(line[1]).toBe(
      'defensive named no target at 5 rebalances, for other reasons at each of them (r_one, r_two, r_three, r_four, and 1 more); its first target came on 2024-06-28.'
    )
    expect(
      sleeveSignalLines([
        { name: 'defensive', rebalances: 1, firstDate: '2024-06-28', reasons: { r_one: 1 } },
      ])[1]
    ).toBe(
      'defensive named no target at 1 rebalance, for other reasons at each of them (r_one); its first target came on 2024-06-28.'
    )
    expect(sleeveSignalLines([])).toEqual([])
  })
})
